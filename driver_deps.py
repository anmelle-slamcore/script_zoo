#!/usr/bin/env python3

import subprocess
import sys
from collections import defaultdict

def run_modinfo(module):
    try:
        out = subprocess.check_output(
            ["modinfo", module],
            stderr=subprocess.DEVNULL,
            text=True,
        )
        return out
    except subprocess.CalledProcessError:
        return None

def parse_modinfo(text):
    depends = []
    softdeps = []

    for line in text.splitlines():
        if line.startswith("depends:"):
            val = line.split(":", 1)[1].strip()
            if val:
                depends.extend(x.strip() for x in val.split(",") if x.strip())

        elif line.startswith("softdep:"):
            # Example: softdep: pre: foo bar post: baz
            val = line.split(":", 1)[1].strip()
            tokens = val.split()
            mode = None
            for tok in tokens:
                if tok == "pre:":
                    mode = "pre"
                elif tok == "post:":
                    mode = "post"
                elif mode:
                    softdeps.append(tok)

    return depends, softdeps

def build_tree(root):
    visited = set()
    edges = []  # (src, dst, kind)

    def dfs(mod):
        if mod in visited:
            return
        visited.add(mod)

        info = run_modinfo(mod)
        if not info:
            return

        depends, softdeps = parse_modinfo(info)

        for d in depends:
            edges.append((mod, d, "depends"))
            dfs(d)

        for s in softdeps:
            edges.append((mod, s, "softdep"))
            dfs(s)

    dfs(root)
    return edges

def emit_dot(root, edges):
    print("digraph moddeps {")
    print("  rankdir=LR;")
    print("  node [shape=box, fontname=monospace];")
    print(f'  "{root}" [style=bold];')

    for src, dst, kind in edges:
        if kind == "softdep":
            print(f'  "{src}" -> "{dst}" [style=dashed];')
        else:
            print(f'  "{src}" -> "{dst}";')

    print("}")

def main():
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <module>")
        sys.exit(1)

    root = sys.argv[1]
    edges = build_tree(root)
    emit_dot(root, edges)

if __name__ == "__main__":
    main()
