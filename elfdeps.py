#!/usr/bin/env python3
import subprocess
import sys
import os

# ============================================================
# Libraries to ignore (substring match on library *name*)
# Examples:
#   "libc", "libm", "libpthread", "ld-linux"
# ============================================================
SKIP_LIB_SUBSTRINGS = [
    "libc",
    "libm",
    "libpthread",
    "libdl",
    "librt",
    "libgcc",
    "libstdc++",
    "ld-linux",
    "libutil",
]

SEARCH_ROOT = "/usr"

def run_readelf(path):
    try:
        return subprocess.check_output(
            ["readelf", "-d", path],
            stderr=subprocess.DEVNULL,
            text=True,
        )
    except subprocess.CalledProcessError:
        return None

def parse_needed(text):
    needed = []
    for line in text.splitlines():
        if "(NEEDED)" in line:
            start = line.find("[")
            end = line.find("]")
            if start != -1 and end != -1:
                needed.append(line[start + 1 : end])
    return needed

def should_skip(libname):
    return any(skip in libname for skip in SKIP_LIB_SUBSTRINGS)

def build_library_index(root):
    index = {}
    for dirpath, _, filenames in os.walk(root):
        for f in filenames:
            if f.endswith(".so") or ".so." in f:
                if f not in index:
                    index[f] = os.path.join(dirpath, f)
    return index

def build_tree(root, lib_index):
    visited = set()
    edges = []
    nodes = set()

    def dfs(path):
        if path in visited:
            return
        visited.add(path)
        nodes.add(path)

        text = run_readelf(path)
        if not text:
            return

        for lib in parse_needed(text):
            if should_skip(lib):
                continue

            resolved = lib_index.get(lib)
            dst = resolved if resolved else lib

            edges.append((path, dst))
            nodes.add(dst)

            if resolved:
                dfs(resolved)

    dfs(os.path.realpath(root))
    return nodes, edges

def emit_dot(nodes, edges, root):
    print("digraph elfdeps {")
    print("  rankdir=LR;")
    print("  node [shape=box, fontname=monospace];")
    print(f'  "{root}" [style=bold];')

    for n in nodes:
        label = os.path.basename(n)
        print(f'  "{n}" [label="{label}"];')

    for src, dst in edges:
        print(f'  "{src}" -> "{dst}";')

    print("}")

def main():
    if len(sys.argv) != 2:
        print(f"Usage: {sys.argv[0]} <elf-binary-or-so>")
        sys.exit(1)

    root = os.path.realpath(sys.argv[1])

    print("/* indexing libraries under /usr ... */", file=sys.stderr)
    lib_index = build_library_index(SEARCH_ROOT)

    nodes, edges = build_tree(root, lib_index)
    emit_dot(nodes, edges, root)

if __name__ == "__main__":
    main()
