//! Ported GPU shader IR optimizations (`VICTORY_ABI_WIDE_LOADS`,
//! `VICTORY_GFX_REG_OPT`, `VICTORY_REMATERIALIZE`, `VICTORY_SCHED_LOADS`):
//! - Constant-buffer row fusion (`fuse_cbuffer_rows`) + constant dword extract folding
//! - Stage-input sinking and localization (`sink_stage_inputs`, `local_inputs`)
//! - Register-pressure relief (`split_integer_lifetime`) and memory-load scheduling (`schedule_read_window`)

use std::collections::{BTreeMap, HashMap, HashSet};

use super::{
    Bin, Cast, Effect, Module, Op, Term, Tree, TypeDef, V, for_each_operand, map_operands, resolve,
};

fn env_enabled_default_off(name: &str) -> bool {
    std::env::var(name).ok().as_deref().is_some_and(|v| {
        let v = v.trim();
        v == "1" || v.eq_ignore_ascii_case("on") || v.eq_ignore_ascii_case("true") || v.eq_ignore_ascii_case("yes")
    })
}

pub(super) fn abi_wide_loads() -> bool {
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ON.get_or_init(|| env_enabled_default_off("VICTORY_ABI_WIDE_LOADS"))
}

pub(super) fn gfx_reg_opt() -> bool {
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ON.get_or_init(|| env_enabled_default_off("VICTORY_GFX_REG_OPT"))
}

pub(super) fn rematerialize_enabled() -> bool {
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ON.get_or_init(|| env_enabled_default_off("VICTORY_REMATERIALIZE"))
}

pub(super) fn sched_loads_enabled() -> bool {
    static ON: std::sync::OnceLock<bool> = std::sync::OnceLock::new();
    *ON.get_or_init(|| env_enabled_default_off("VICTORY_SCHED_LOADS"))
}

fn schedule_room(peak: usize) -> bool {
    [40, 48, 64, 80]
        .into_iter()
        .find(|&limit| limit >= peak)
        .is_some_and(|limit| peak + 5 <= limit)
}

impl Module {
    fn is_counted_scalar(&self, id: u32) -> bool {
        matches!(
            self.types[self.insts[id as usize].ty.0 as usize],
            TypeDef::Int(1 | 16 | 32 | 64) | TypeDef::Float | TypeDef::Double
        )
    }

    fn compute_block_peaks(&self, tree: &Tree) -> Vec<usize> {
        let nb = self.blocks.len();
        let ni = self.insts.len();
        let mut def_blk = vec![usize::MAX; ni];
        for &b in &tree.order {
            for &id in self.blocks[b].phis.iter().chain(&self.blocks[b].body) {
                if self.is_counted_scalar(id) {
                    def_blk[id as usize] = b;
                }
            }
        }
        let mut last_use: Vec<(usize, usize)> = vec![(usize::MAX, 0); ni];
        let mut cross_live: Vec<usize> = vec![0; nb];
        for &b in &tree.order {
            for &p in &self.blocks[b].phis {
                if let Op::Phi(incoming) = &self.insts[p as usize].op {
                    for &(v, from) in incoming {
                        if let V::Inst(u) = v
                            && from < nb
                            && def_blk[u as usize] != from
                            && def_blk[u as usize] != usize::MAX
                        {
                            cross_live[from] += 1;
                        }
                    }
                }
            }
            for (pos, &id) in self.blocks[b].body.iter().enumerate() {
                for_each_operand(&self.insts[id as usize].op, |v| {
                    if let V::Inst(u) = v
                        && def_blk[u as usize] != usize::MAX
                    {
                        if def_blk[u as usize] == b {
                            last_use[u as usize] = (b, pos);
                        } else {
                            cross_live[b] += 1;
                        }
                    }
                });
            }
            if let Some(Term::CondBr(V::Inst(u), _, _)) = self.blocks[b].term
                && def_blk[u as usize] == b
            {
                last_use[u as usize] = (b, self.blocks[b].body.len());
            }
        }
        let mut peaks = vec![0usize; nb];
        for &b in &tree.order {
            let mut active = cross_live[b].min(32);
            let mut peak = active;
            let mut die_at: HashMap<usize, usize> = HashMap::new();
            for (pos, &id) in self.blocks[b].body.iter().enumerate() {
                if let Some(&died) = die_at.get(&pos) {
                    active = active.saturating_sub(died);
                }
                if def_blk[id as usize] == b {
                    let (ub, upos) = last_use[id as usize];
                    if ub == b && upos > pos {
                        active += 1;
                        *die_at.entry(upos).or_default() += 1;
                        peak = peak.max(active);
                    }
                }
            }
            peaks[b] = peak;
        }
        peaks
    }

    fn cheap_integer(&self, id: u32) -> bool {
        let inst = &self.insts[id as usize];
        match inst.op {
            Op::Bin(
                Bin::Add | Bin::Sub | Bin::Or | Bin::And | Bin::Xor | Bin::Shl | Bin::LShr | Bin::AShr,
                ..,
            ) => self.int_bits(inst.ty) == Some(32),
            Op::Cmp(_, a, _) => self.int_bits(self.type_of(a)) == Some(32),
            _ => false,
        }
    }

    pub(super) fn relieve_pressure(&mut self, remat: bool, schedule: bool) {
        let tree = self.dominator_tree();
        let peaks = self.compute_block_peaks(&tree);
        for &b in &tree.order {
            if self.blocks[b].body.len() < 12 {
                continue;
            }
            if remat && peaks[b] >= 48 {
                self.split_integer_lifetime(b, 24);
            }
            if schedule && schedule_room(peaks[b]) {
                self.schedule_read_window(b, 12);
            }
        }
    }

    fn split_integer_lifetime(&mut self, b: usize, min_gap: usize) {
        let body = std::mem::take(&mut self.blocks[b].body);
        let mut last = HashMap::new();
        let mut pinned = HashSet::new();
        let mut out = Vec::with_capacity(body.len());
        for (pos, &id) in body.iter().enumerate() {
            for_each_operand(&self.insts[id as usize].op, |v| {
                last.insert(v, pos);
            });
        }
        let mut previous = HashMap::new();
        for (pos, id) in body.into_iter().enumerate() {
            let mut operands = Vec::new();
            for_each_operand(&self.insts[id as usize].op, |v| {
                if let V::Inst(_) = v {
                    operands.push(v);
                }
            });
            for v in operands {
                let V::Inst(src) = v else { continue };
                let Some(prev) = previous.insert(v, pos) else {
                    continue;
                };
                if pos - prev < min_gap
                    || last[&v] != pos
                    || pinned.contains(&v)
                    || !self.cheap_integer(src)
                {
                    continue;
                }
                let mut live = true;
                for_each_operand(&self.insts[src as usize].op, |input| {
                    if matches!(input, V::Inst(_)) {
                        live &= last.get(&input).is_some_and(|&end| end > pos);
                        pinned.insert(input);
                    }
                });
                if !live {
                    continue;
                }
                let copy = self.insts.len() as u32;
                self.insts.push(self.insts[src as usize].clone());
                out.push(copy);
                map_operands(&mut self.insts[id as usize].op, |x| {
                    if x == v { V::Inst(copy) } else { x }
                });
            }
            out.push(id);
        }
        self.blocks[b].body = out;
    }

    fn schedule_read_window(&mut self, b: usize, window: usize) {
        let mut body = std::mem::take(&mut self.blocks[b].body);
        let mut floor = 0;
        for end in 1..body.len() {
            let id = body[end];
            let Op::Call(f, args) = &self.insts[id as usize].op else {
                continue;
            };
            let name = &self.funcs[*f as usize].name;
            if self.raw_srv_load(id).is_none() && !name.starts_with("dx.op.textureLoad.") {
                continue;
            }
            let mut begin = end;
            while begin > floor.max(end.saturating_sub(window)) {
                let prior = body[begin - 1];
                if args.contains(&V::Inst(prior))
                    || !matches!(
                        self.insts[prior as usize].op,
                        Op::Bin(..) | Op::Cast(..) | Op::Cmp(..) | Op::Select(..)
                    )
                {
                    break;
                }
                begin -= 1;
            }
            body[begin..=end].rotate_right(1);
            floor = end + 1;
        }
        self.blocks[b].body = body;
    }

    fn delay_input_casts(&mut self) {
        let effects = self.effects();
        for b in 0..self.blocks.len() {
            let body = &self.blocks[b].body;
            if body.len() < 12 {
                continue;
            }
            let mut reads = HashMap::new();
            for &id in body {
                if let Op::Call(f, args) = &self.insts[id as usize].op
                    && self.funcs[*f as usize].name.starts_with("dx.op.loadInput.")
                    && args.iter().all(|v| matches!(v, V::Const(_)))
                {
                    reads.insert(id, 0usize);
                }
            }
            if reads.is_empty() {
                continue;
            }
            let mut casts: HashMap<u32, (u32, usize, usize)> = HashMap::new();
            let mut pending = HashMap::new();
            let mut epoch = 0usize;
            for (at, &id) in body.iter().enumerate() {
                let op = &self.insts[id as usize].op;
                for_each_operand(op, |v| {
                    let V::Inst(src) = v else { return };
                    if let Some(count) = reads.get_mut(&src) {
                        *count += 1;
                    }
                    if let Some((input, start, segment)) = casts.remove(&src)
                        && epoch == segment
                        && at >= start + 8
                        && self.lane_local_use(id)
                    {
                        pending.insert(src, (input, id));
                    }
                });
                if let Op::Cast(Cast::Bitcast | Cast::ZExt, V::Inst(input)) = *op
                    && reads.contains_key(&input)
                {
                    casts.insert(id, (input, at, epoch));
                }
                if matches!(self.class(&effects, id), Effect::Writes | Effect::Lanes) {
                    epoch += 1;
                }
            }
            pending.retain(|_, (input, _)| reads[&*input] == 1);
            if pending.is_empty() {
                continue;
            }
            let mut before: HashMap<u32, Vec<u32>> = HashMap::new();
            let mut out = Vec::with_capacity(body.len());
            for &id in body {
                if let Some((_, first)) = pending.get(&id) {
                    before.entry(*first).or_default().push(id);
                } else {
                    if let Some(ids) = before.remove(&id) {
                        out.extend(ids);
                    }
                    out.push(id);
                }
            }
            self.blocks[b].body = out;
        }
    }

    pub(super) fn local_inputs(&mut self) {
        if !self.funcs.iter().any(|f| f.name.starts_with("dx.op.loadInput.")) {
            return;
        }
        self.delay_input_casts();
        let mut repl = vec![None; self.insts.len()];
        for block in &mut self.blocks {
            let mut seen = HashMap::new();
            let mut pending = BTreeMap::new();
            let mut out = Vec::with_capacity(block.body.len());
            for id in std::mem::take(&mut block.body) {
                let op = &self.insts[id as usize].op;
                if let Op::Call(f, args) = op
                    && self.funcs[*f as usize].name.starts_with("dx.op.loadInput.")
                    && args.iter().all(|arg| matches!(arg, V::Const(_)))
                {
                    let first = *seen.entry((*f, args.clone())).or_insert(id);
                    if first != id {
                        repl[id as usize] = Some(V::Inst(first));
                    } else {
                        pending.insert(id, ());
                    }
                    continue;
                }
                for_each_operand(op, |arg| {
                    if let V::Inst(src) = resolve(&repl, arg)
                        && pending.remove(&src).is_some()
                    {
                        out.push(src);
                    }
                });
                out.push(id);
            }
            out.extend(pending.into_keys());
            block.body = out;
        }
        self.rewrite_values(&repl);
    }

    fn lane_local_use(&self, i: u32) -> bool {
        let op = &self.insts[i as usize].op;
        match op {
            Op::Bin(..) | Op::Cast(..) | Op::Cmp(..) | Op::Select(..) | Op::Extract(..) => true,
            Op::Call(f, _) => {
                self.propagates_demand(op) || self.funcs[*f as usize].name.starts_with("dx.op.storeOutput.")
            }
            _ => false,
        }
    }

    fn loop_depths(&self, tree: &Tree) -> Vec<u32> {
        let nb = self.blocks.len();
        let mut depth = vec![0u32; nb];
        let mut headers: HashMap<usize, Vec<usize>> = HashMap::new();
        for &h in &tree.order {
            for &p in &tree.preds[h] {
                if Self::dominates(&tree.idom, h, p) {
                    headers.entry(h).or_default().push(p);
                }
            }
        }
        let mut in_loop = vec![false; nb];
        let mut work = Vec::new();
        for (h, tails) in headers {
            in_loop.fill(false);
            in_loop[h] = true;
            work.clear();
            for t in tails {
                if !in_loop[t] {
                    in_loop[t] = true;
                    work.push(t);
                }
            }
            while let Some(b) = work.pop() {
                for &p in &tree.preds[b] {
                    if p < nb && !in_loop[p] {
                        in_loop[p] = true;
                        work.push(p);
                    }
                }
            }
            for b in 0..nb {
                if in_loop[b] {
                    depth[b] += 1;
                }
            }
        }
        depth
    }

    pub(super) fn sink_stage_inputs(&mut self) -> bool {
        if self.blocks.len() < 2 {
            return false;
        }
        let is_input: Vec<bool> = self
            .funcs
            .iter()
            .map(|f| f.name.starts_with("dx.op.loadInput."))
            .collect();
        if !is_input.iter().any(|&r| r) {
            return false;
        }
        let tree = self.dominator_tree();
        let loop_depth = self.loop_depths(&tree);
        let reached = |b: usize| b == 0 || tree.idom.get(b).is_some_and(|&d| d != usize::MAX);
        let mut changed = false;
        for round in 0..2 {
            let ni = self.insts.len();
            let input_call = |m: &Self, v: V| {
                matches!(m.op_of(v), Some(Op::Call(f, _)) if is_input[*f as usize])
            };
            let movable = |m: &Self, id: u32| match &m.insts[id as usize].op {
                Op::Call(f, _) => round == 1 && is_input[*f as usize],
                &Op::Cast(Cast::Bitcast | Cast::ZExt, src) => round == 0 && input_call(m, src),
                _ => false,
            };
            let mut lca = vec![usize::MAX; ni];
            let mut pinned = vec![false; ni];
            let add_use = |lca: &mut [usize], v: V, at: usize| {
                if let V::Inst(u) = v {
                    let cur = lca[u as usize];
                    lca[u as usize] = if cur == usize::MAX { at } else { tree.common(cur, at) };
                }
            };
            for &b in &tree.order {
                for &p in &self.blocks[b].phis {
                    if let Op::Phi(incoming) = &self.insts[p as usize].op {
                        for &(v, from) in incoming {
                            if reached(from) {
                                add_use(&mut lca, v, from);
                            } else if let V::Inst(u) = v {
                                pinned[u as usize] = true;
                            }
                        }
                    }
                }
                for &id in &self.blocks[b].body {
                    let local = self.lane_local_use(id);
                    for_each_operand(&self.insts[id as usize].op, |v| {
                        add_use(&mut lca, v, b);
                        if !local
                            && let V::Inst(u) = v
                        {
                            pinned[u as usize] = true;
                        }
                    });
                }
                if let Some(Term::CondBr(v, _, _)) = self.blocks[b].term {
                    add_use(&mut lca, v, b);
                }
            }
            for (b, blk) in self.blocks.iter().enumerate() {
                if reached(b) {
                    continue;
                }
                for &id in blk.phis.iter().chain(&blk.body) {
                    for_each_operand(&self.insts[id as usize].op, |v| {
                        if let V::Inst(u) = v {
                            pinned[u as usize] = true;
                        }
                    });
                }
                if let Some(Term::CondBr(V::Inst(u), _, _)) = blk.term {
                    pinned[u as usize] = true;
                }
            }
            let mut moved = vec![false; ni];
            let mut prefix: Vec<Vec<u32>> = vec![Vec::new(); self.blocks.len()];
            for &b in &tree.order {
                for &id in &self.blocks[b].body {
                    if pinned[id as usize] || lca[id as usize] == usize::MAX || !movable(self, id) {
                        continue;
                    }
                    let mut dst = lca[id as usize];
                    while dst != b && loop_depth[dst] > loop_depth[b] {
                        dst = tree.idom[dst];
                    }
                    if dst == b || !Self::dominates(&tree.idom, b, dst) {
                        continue;
                    }
                    moved[id as usize] = true;
                    prefix[dst].push(id);
                    changed = true;
                }
            }
            if !changed {
                continue;
            }
            for &b in &tree.order {
                let mut body = std::mem::take(&mut prefix[b]);
                for id in self.blocks[b].body.drain(..) {
                    if !moved[id as usize] {
                        body.push(id);
                    }
                }
                self.blocks[b].body = body;
            }
        }
        changed
    }

    fn split_wrapping_sum(&self, at: V, depth: u32, terms: &mut Vec<V>, offset: &mut u32) {
        if let Some((32, k)) = self.int_k(at) {
            *offset = offset.wrapping_add(k as u32);
            return;
        }
        if depth != 0 {
            match self.op_of(at) {
                Some(&Op::Bin(Bin::Add, a, b)) => {
                    self.split_wrapping_sum(a, depth - 1, terms, offset);
                    return self.split_wrapping_sum(b, depth - 1, terms, offset);
                }
                Some(&Op::Bin(Bin::Or, a, b)) => {
                    for (base, literal) in [(a, b), (b, a)] {
                        if let Some((32, k)) = self.int_k(literal)
                            && self.low_bits_zero(base, u64::BITS - k.leading_zeros(), 6)
                        {
                            *offset = offset.wrapping_add(k as u32);
                            return self.split_wrapping_sum(base, depth - 1, terms, offset);
                        }
                    }
                }
                _ => {}
            }
        }
        terms.push(at);
    }

    fn row_aligned_address(&self, at: V) -> Option<(Vec<V>, u32)> {
        let mut terms = Vec::new();
        let mut offset = 0u32;
        self.split_wrapping_sum(at, 6, &mut terms, &mut offset);
        if terms.is_empty() || !terms.iter().all(|&t| self.low_bits_zero(t, 4, 6)) {
            return None;
        }
        terms.sort_unstable();
        Some((terms, offset))
    }

    pub(super) fn fuse_cbuffer_rows(&mut self, cross_block: bool) -> bool {
        if self.blocks.is_empty() {
            return false;
        }
        let is_row_read: Vec<bool> = self
            .funcs
            .iter()
            .map(|f| f.name.starts_with("dx.op.cbufferLoadLegacy."))
            .collect();
        if !is_row_read.iter().any(|&r| r) {
            return false;
        }
        let tree = self.dominator_tree();
        let mut repl: Vec<Option<V>> = vec![None; self.insts.len()];
        let mut seen: HashMap<(u32, V, Vec<V>, u32), Vec<(u32, usize)>> = HashMap::new();
        let mut dwords: Vec<(u32, u32)> = Vec::new();
        for &b in &tree.order {
            for &i in &self.blocks[b].body {
                match &self.insts[i as usize].op {
                    Op::Call(f, args) if self.funcs[*f as usize].name == "dx.op.tertiary.i32" => {
                        if let &[opcode, width, by, at] = args.as_slice()
                            && self.int_k(opcode) == Some((32, 52))
                            && self.int_k(width) == Some((32, 2))
                            && self.int_k(by) == Some((32, 2))
                            && let Some((_, offset)) = self.row_aligned_address(at)
                        {
                            dwords.push((i, (offset >> 2) & 3));
                        }
                    }
                    Op::Call(f, args) if is_row_read[*f as usize] => {
                        let &[_, handle, row] = args.as_slice() else {
                            continue;
                        };
                        let at = match self.op_of(row) {
                            Some(&Op::Bin(Bin::LShr, at, by)) if self.int_k(by) == Some((32, 4)) => at,
                            Some(Op::Call(g, a))
                                if self.funcs[*g as usize].name == "dx.op.tertiary.i32"
                                    && a.len() == 4
                                    && self.int_k(a[0]) == Some((32, 52))
                                    && self.int_k(a[1]) == Some((32, 28))
                                    && self.int_k(a[2]) == Some((32, 4)) =>
                            {
                                a[3]
                            }
                            _ => continue,
                        };
                        let Some((terms, offset)) = self.row_aligned_address(at) else {
                            continue;
                        };
                        let reads = seen.entry((*f, handle, terms, offset >> 4)).or_default();
                        let earlier = reads
                            .iter()
                            .find(|&&(_, at)| at == b || (cross_block && Self::dominates(&tree.idom, at, b)));
                        match earlier {
                            Some(&(first, _)) => repl[i as usize] = Some(V::Inst(first)),
                            None => reads.push((i, b)),
                        }
                    }
                    &Op::Bin(Bin::And, x, y) => {
                        let (shifted, mask) = if self.int_k(y).is_some() { (x, y) } else { (y, x) };
                        if self.int_k(mask) != Some((32, 3)) {
                            continue;
                        }
                        let Some(&Op::Bin(Bin::LShr, at, by)) = self.op_of(shifted) else {
                            continue;
                        };
                        if self.int_k(by) != Some((32, 2)) {
                            continue;
                        }
                        if let Some((_, offset)) = self.row_aligned_address(at) {
                            dwords.push((i, (offset >> 2) & 3));
                        }
                    }
                    _ => {}
                }
            }
        }
        for (i, dword) in dwords {
            repl[i as usize] = Some(self.i32(dword));
        }
        if repl.iter().all(Option::is_none) {
            return false;
        }
        for blk in &mut self.blocks {
            blk.body.retain(|&i| repl[i as usize].is_none());
        }
        self.rewrite_values(&repl);
        true
    }
}

#[cfg(test)]
mod tests {
    use super::super::super::Attr;
    use super::*;
    use crate::emit::bitcode::pred;

    #[test]
    fn fuse_cbuffer_rows_merges_duplicate_row_aligned_reads_and_folds_dwords() {
        let mut s = crate::emit::shader::Shader::new(false);
        let b = s.entry;
        let ptr_idx = s.m.global("idx", s.t.i32, 3);
        let ptr_out = s.m.global("out", s.t.i32, 3);
        let raw_idx = s.m.load(b, ptr_idx);
        let c4 = s.m.i32(4);
        let c0 = s.m.i32(0);
        let c8 = s.m.i32(8);
        let c2 = s.m.i32(2);
        let c3 = s.m.i32(3);
        let aligned = s.m.bin(b, Bin::Shl, raw_idx, c4);
        let addr0 = s.m.bin(b, Bin::Add, aligned, c0);
        let addr2 = s.m.bin(b, Bin::Add, aligned, c8);
        let row0 = s.m.bin(b, Bin::LShr, addr0, c4);
        let row2 = s.m.bin(b, Bin::LShr, addr2, c4);
        let h_ty = s.t.handle;
        let f_cb = s.m.func_ty(s.t.cbuf_ret, vec![s.t.i32, h_ty, s.t.i32]);
        let cb_v = s.m.function("dx.op.cbufferLoadLegacy.i32", f_cb, Some(Attr::ReadOnly), false);
        let V::Func(cb_fn) = cb_v else { unreachable!() };
        let handle = s.m.undef(h_ty);
        let op_cb = s.m.i32(59);
        let ld0 = s.m.call(b, cb_v, vec![op_cb, handle, row0]);
        let ld2 = s.m.call(b, cb_v, vec![op_cb, handle, row2]);
        let dw2_sh = s.m.bin(b, Bin::LShr, addr2, c2);
        let dw2 = s.m.bin(b, Bin::And, dw2_sh, c3);
        let e0 = s.m.extract(b, ld0, 0);
        let e2 = s.m.extract(b, ld2, 2);
        let sum0 = s.m.bin(b, Bin::Add, e0, e2);
        let sum1 = s.m.bin(b, Bin::Add, sum0, dw2);
        s.m.store(b, ptr_out, sum1);
        s.m.terminate(b, Term::Ret);

        assert!(s.m.fuse_cbuffer_rows(true));
        let cb_calls = s.m.blocks[b]
            .body
            .iter()
            .filter(|&&id| matches!(s.m.insts[id as usize].op, Op::Call(f, _) if f == cb_fn))
            .count();
        assert_eq!(cb_calls, 1, "two reads in the same 16-byte cbuffer row must fuse into one");
    }

    #[test]
    fn sink_stage_inputs_and_local_inputs_delay_load_without_loop_sinking() {
        let mut s = crate::emit::shader::Shader::new(true);
        let entry = s.entry;
        let cond_ptr = s.m.global("cond", s.t.i32, 3);
        let out_ptr = s.m.global("out", s.t.f32, 3);
        let f_in = s.m.func_ty(s.t.f32, vec![s.t.i32, s.t.i32, s.t.i32, s.t.i32, s.t.i32]);
        let in_fn = s.m.function("dx.op.loadInput.f32", f_in, Some(Attr::ReadNone), false);
        let z = s.m.i32(0);
        let i8_z = s.m.i8(0);
        let inp = s.m.call(entry, in_fn, vec![z, z, z, z, i8_z]);
        let c = s.m.load(entry, cond_ptr);
        let cmp = s.m.cmp(entry, pred::NE, c, z);
        let arm = s.m.new_block();
        let exit = s.m.new_block();
        s.m.terminate(entry, Term::CondBr(cmp, arm, exit));
        let one = s.m.f32(1.0f32.to_bits());
        let added = s.m.bin(arm, Bin::Add, inp, one);
        s.m.terminate(arm, Term::Br(exit));
        let phi = s.m.phi(exit, s.t.f32);
        s.m.set_phi(phi, vec![(added, arm), (one, entry)]);
        s.m.store(exit, out_ptr, phi);
        s.m.terminate(exit, Term::Ret);

        assert!(s.m.sink_stage_inputs());
        assert!(!s.m.blocks[entry].body.iter().any(|&id| id == match inp {
            V::Inst(x) => x,
            _ => unreachable!(),
        }));
        assert!(s.m.blocks[arm].body.iter().any(|&id| id == match inp {
            V::Inst(x) => x,
            _ => unreachable!(),
        }));
        s.m.local_inputs();
    }

    #[test]
    fn schedule_read_window_hoists_texture_load_above_alu() {
        let mut s = crate::emit::shader::Shader::new(false);
        let b = s.entry;
        let ptr_x = s.m.global("sx", s.t.f32, 3);
        let ptr_o = s.m.global("so", s.t.f32, 3);
        let x = s.m.load(b, ptr_x);
        let one = s.m.f32(1.0f32.to_bits());
        let mut acc = x;
        for _ in 0..8 {
            acc = s.m.bin(b, Bin::Add, acc, one);
        }
        let f_tex = s.m.func_ty(s.t.f32, vec![s.t.i32, s.t.handle, s.t.i32]);
        let tex_fn = s.m.function("dx.op.textureLoad.f32", f_tex, Some(Attr::ReadOnly), false);
        let handle = s.m.undef(s.t.handle);
        let z = s.m.i32(0);
        let tex = s.m.call(b, tex_fn, vec![z, handle, z]);
        let res = s.m.bin(b, Bin::Add, acc, tex);
        s.m.store(b, ptr_o, res);
        s.m.terminate(b, Term::Ret);

        s.m.schedule_read_window(b, 12);
        let pos = s.m.blocks[b]
            .body
            .iter()
            .position(|&id| id == match tex { V::Inst(i) => i, _ => unreachable!() })
            .unwrap();
        assert!(pos < 3, "textureLoad must be hoisted earlier across independent ALU ops (pos={pos})");
    }

    #[test]
    fn split_integer_lifetime_rematerializes_long_gap_integer_op() {
        let mut s = crate::emit::shader::Shader::new(false);
        let b = s.entry;
        let ptr_x = s.m.global("rx", s.t.i32, 3);
        let ptr_y = s.m.global("ry", s.t.i32, 3);
        let x = s.m.load(b, ptr_x);
        let c1 = s.m.i32(1);
        let mut long_live = s.m.bin(b, Bin::Add, x, c1);
        let mut cur = s.m.bin(b, Bin::Add, long_live, c1);
        for _ in 0..26 {
            cur = s.m.bin(b, Bin::Add, cur, c1);
        }
        let second_use = s.m.bin(b, Bin::Add, cur, long_live);
        long_live = s.m.bin(b, Bin::Add, second_use, x);
        s.m.store(b, ptr_y, long_live);
        s.m.terminate(b, Term::Ret);

        let before = s.m.insts.len();
        s.m.split_integer_lifetime(b, 24);
        assert!(s.m.insts.len() > before, "expected cheap integer op to be rematerialized at distant last use");
    }
}
