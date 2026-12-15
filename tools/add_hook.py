#!/usr/bin/env python3
"""
add_hook.py — Add a routed Windows API call to the project.

Usage: python3 tools/add_hook.py <FunctionName> --kind syscall|ntdll|winapi

Fetches syscall and ntdll signatures from NTDoc and WinAPI signatures from
Microsoft Learn, computes their hashes, then updates the generated sections in:
  include/lib/hashing.h
  include/lib/functiondefs.h
  include/lib/hooks.h
  src/lib/hooks.c
"""

import argparse
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request
from html.parser import HTMLParser

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(SCRIPT_DIR)

HASHING_H = os.path.join(ROOT, "include/lib/hashing.h")
FUNCTIONDEFS_H = os.path.join(ROOT, "include/lib/functiondefs.h")
HOOKS_H = os.path.join(ROOT, "include/lib/hooks.h")
HOOKS_C = os.path.join(ROOT, "src/lib/hooks.c")

# --------------------------------------------------------------------------- #
# HTML parsing — extract text from <pre><code> blocks                         #
# --------------------------------------------------------------------------- #


class PreCodeExtractor(HTMLParser):
    def __init__(self):
        super().__init__()
        self.blocks = []
        self._in_pre = False
        self._in_code = False
        self._buf = ""

    def handle_starttag(self, tag, attrs):
        if tag == "pre":
            self._in_pre = True
        elif tag == "code" and self._in_pre:
            self._in_code = True
            self._buf = ""

    def handle_endtag(self, tag):
        if tag == "code" and self._in_code:
            self._in_code = False
            self.blocks.append(self._buf)
            self._buf = ""
        elif tag == "pre":
            self._in_pre = False

    def handle_data(self, data):
        if self._in_code:
            self._buf += data

    def handle_entityref(self, name):
        entities = {"lt": "<", "gt": ">", "amp": "&", "quot": '"', "apos": "'"}
        if self._in_code:
            self._buf += entities.get(name, "")

    def handle_charref(self, name):
        if self._in_code:
            try:
                ch = chr(int(name[1:], 16) if name.startswith("x") else int(name))
                self._buf += ch
            except ValueError:
                pass


# --------------------------------------------------------------------------- #
# Fetching & parsing the ntdoc signature                                      #
# --------------------------------------------------------------------------- #

# Qualifiers that precede the return type
_QUALIFIERS = {
    "NTSYSCALLAPI",
    "NTSYSAPI",
    "WINBASEAPI",
    "NTHALAPI",
    "DECLSPEC_NORETURN",
    "FORCEINLINE",
    "EXTERN_C",
}

# Calling conventions
_CALLCONVS = {
    "NTAPI",
    "WINAPI",
    "APIENTRY",
    "CALLBACK",
    "__cdecl",
    "__stdcall",
    "__fastcall",
}

# SAL annotation → (in_qual, out_qual, optional)
_SAL_MAP = {
    "_In_": ("IN", "", False),
    "_Out_": ("", "OUT", False),
    "_Inout_": ("IN", "OUT", False),
    "_In_opt_": ("IN", "", True),
    "_Out_opt_": ("", "OUT", True),
    "_Inout_opt_": ("IN", "OUT", True),
    "_Reserved_": ("IN", "", False),
    "_Outptr_": ("", "OUT", False),
    "_Outptr_opt_": ("", "OUT", True),
}


def fetch_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return resp.read().decode("utf-8", errors="replace")
    except urllib.error.HTTPError as e:
        raise SystemExit(f"error: HTTP {e.code} fetching {url}")
    except urllib.error.URLError as e:
        raise SystemExit(f"error: could not fetch {url}: {e.reason}")


def find_winapi_url(func_name):
    query = urllib.parse.urlencode(
        {"search": func_name, "locale": "en-us", "scope": "Desktop"}
    )
    payload = json.loads(fetch_url(f"https://learn.microsoft.com/api/search?{query}"))
    results = payload.get("results", [])
    expected_title = f"{func_name} function".lower()

    for result in results:
        if result.get("title", "").lower().startswith(expected_title):
            return result["url"]

    for result in results:
        url = result.get("url", "")
        if url.lower().rstrip("/").endswith("-" + func_name.lower()):
            return url

    raise SystemExit(
        f"error: could not find an exact Microsoft Learn page for '{func_name}'; "
        "pass --url explicitly"
    )


def extract_winapi_module(html):
    match = re.search(
        r'<meta\s+name=["\']req\.dll["\']\s+content=["\']([^"\']+)',
        html,
        re.IGNORECASE,
    )
    if not match or not match.group(1).strip():
        raise SystemExit(
            "error: Microsoft Learn page does not identify the API DLL; pass --module"
        )
    return normalize_module(match.group(1))


def extract_signature_text(html, func_name):
    parser = PreCodeExtractor()
    parser.feed(html)

    candidates = [b for b in parser.blocks if func_name in b and "(" in b]
    if not candidates:
        raise SystemExit(
            f"error: could not find a code block containing '{func_name}' on ntdoc.\n"
            f"The function may not be documented there."
        )
    # Prefer the block that looks most like a declaration (has a semicolon)
    with_semi = [b for b in candidates if ";" in b]
    return (with_semi or candidates)[0]


def parse_sal(annotation):
    """Return (in_qual, out_qual, optional) for a SAL annotation token."""
    # Strip trailing underscores variants like _In_reads_(n)
    for key, val in _SAL_MAP.items():
        if annotation == key or annotation.startswith(key.rstrip("_") + "_"):
            return val
    return ("", "", False)


def parse_param_line(line):
    """
    Parse one parameter line such as:
        _In_ HANDLE ProcessHandle,
        _Inout_ PVOID *BaseAddress,
        _In_opt_ PVOID BaseAddress OPTIONAL,

    Returns dict: {sal_in, sal_out, optional, type, name}
    or None for VOID / empty lines.
    """
    line = line.strip().rstrip(",").strip()
    if not line or line.upper() == "VOID":
        return None

    # Microsoft Learn uses annotations such as [in], [out, optional].
    bracket_annotation = re.match(r"^\[([^]]+)\]\s*", line)
    bracket_parts = []
    if bracket_annotation:
        bracket_parts = [
            part.strip().lower() for part in bracket_annotation.group(1).split(",")
        ]
        line = line[bracket_annotation.end() :].strip()

    tokens = line.split()
    if not tokens:
        return None

    sal_in = "IN" if "in" in bracket_parts else ""
    sal_out = "OUT" if "out" in bracket_parts else ""
    optional = "optional" in bracket_parts
    idx = 0

    # Consume leading SAL annotations
    while idx < len(tokens):
        tok = tokens[idx]
        if tok.startswith("_") or tok in ("IN", "OUT", "OPTIONAL"):
            if tok == "OPTIONAL":
                optional = True
            else:
                si, so, opt = parse_sal(tok)
                if si:
                    sal_in = si
                if so:
                    sal_out = so
                if opt:
                    optional = True
            idx += 1
        else:
            break

    remaining = tokens[idx:]

    # Trailing OPTIONAL keyword
    if remaining and remaining[-1] == "OPTIONAL":
        optional = True
        remaining = remaining[:-1]

    if not remaining:
        return None

    # The last token is the parameter name; everything before is the type.
    # Handle pointer stars attached to name, e.g. "*BaseAddress"
    name_tok = remaining[-1]
    type_toks = remaining[:-1]

    # Stars may be part of the name token: "*BaseAddress" → type gets "*"
    stars = ""
    while name_tok.startswith("*"):
        stars += "*"
        name_tok = name_tok[1:]

    type_str = " ".join(type_toks) + (" " + stars if stars else "")
    type_str = type_str.strip()

    return {
        "sal_in": sal_in,
        "sal_out": sal_out,
        "optional": optional,
        "type": type_str,
        "name": name_tok,
    }


def parse_signature(text, func_name):
    """Parse either an NTDoc SAL declaration or a Microsoft Learn declaration."""
    match = re.search(r"\b" + re.escape(func_name) + r"\s*\(", text)
    if not match:
        raise SystemExit(
            f"error: cannot locate '{func_name}(' in the signature block:\n{text}"
        )

    prefix = text[: match.start()].strip()
    prefix_without_comments = re.sub(r"/\*.*?\*/", "", prefix, flags=re.DOTALL)
    prefix_without_comments = re.sub(r"//.*", "", prefix_without_comments)
    prefix_lines = [
        line.strip()
        for line in prefix_without_comments.splitlines()
        if line.strip() and not line.lstrip().startswith("#")
    ]
    prefix_tokens = " ".join(prefix_lines).split()
    callconv = next(
        (token for token in reversed(prefix_tokens) if token in _CALLCONVS), ""
    )

    ret_type = ""
    for line in reversed(prefix_lines):
        tokens = [
            token
            for token in line.split()
            if token not in _QUALIFIERS
            and token not in _CALLCONVS
            and not (token.startswith("_") and token.endswith("_"))
        ]
        if tokens:
            ret_type = " ".join(tokens)
            break
    if not ret_type:
        raise SystemExit(f"error: cannot determine return type from:\n{text}")

    if not callconv:
        if func_name.startswith(
            ("Nt", "Rtl", "Ldr", "Zw", "Ki", "Mm", "Io", "Se", "Ob")
        ):
            callconv = "NTAPI"
        else:
            callconv = "WINAPI"

    open_paren = text.find("(", match.start())
    depth = 0
    close_paren = None
    for index in range(open_paren, len(text)):
        char = text[index]
        if char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
            if depth == 0:
                close_paren = index
                break
    if close_paren is None:
        raise SystemExit(f"error: unterminated parameter list in:\n{text}")

    param_block = text[open_paren + 1 : close_paren].strip()
    params_raw = []
    paren_depth = bracket_depth = 0
    buf = ""
    for char in param_block:
        if char == "(":
            paren_depth += 1
        elif char == ")":
            paren_depth -= 1
        elif char == "[":
            bracket_depth += 1
        elif char == "]":
            bracket_depth -= 1

        if char == "," and paren_depth == 0 and bracket_depth == 0:
            params_raw.append(buf.strip())
            buf = ""
        else:
            buf += char
    if buf.strip():
        params_raw.append(buf.strip())

    params = []
    for raw_param in params_raw:
        param = parse_param_line(raw_param)
        if param:
            params.append(param)

    return {"ret_type": ret_type, "callconv": callconv, "params": params}


# --------------------------------------------------------------------------- #
# Hash helpers                                                                 #
# --------------------------------------------------------------------------- #


def compute_hash(func_name):
    """Return the project's case-insensitive 64-bit djb2 API hash."""
    value = 0x1337
    for char in func_name:
        codepoint = ord(char.lower() if "A" <= char <= "Z" else char)
        value = (value * 33 + codepoint) & 0xFFFFFFFFFFFFFFFF
    return value


def hash_define_name(func_name):
    return func_name.upper() + "_HASH"


def format_hash(val):
    """Add ULL when the value exceeds signed 64-bit range."""
    if val >= (1 << 63):
        return f"{val}ULL"
    return str(val)


# --------------------------------------------------------------------------- #
# Module selection                                                             #
# --------------------------------------------------------------------------- #


def normalize_module(module):
    module = os.path.basename(module.strip()).lower()
    if module.endswith(".dll"):
        module = module[:-4]
    if not module or not re.fullmatch(r"[a-z0-9_.-]+", module):
        raise SystemExit(f"error: invalid module name '{module}'")
    return module


def module_hash_macro(module):
    return re.sub(r"[^A-Z0-9]", "_", module.upper()) + "_HASH"


# --------------------------------------------------------------------------- #
# Code generators                                                              #
# --------------------------------------------------------------------------- #


def typedef_block(func_name, sig):
    """Generate the typedef for functiondefs.h."""
    tname = func_name.upper()
    callconv = sig["callconv"]
    ret = sig["ret_type"]
    params = sig["params"]

    if not params:
        param_str = "VOID"
    else:
        parts = []
        for p in params:
            qual = " ".join(filter(None, [p["sal_in"], p["sal_out"]])) or ""
            optional = " OPTIONAL" if p["optional"] else ""
            parts.append(
                f"    {(qual + ' ') if qual else ''}{p['type']} {p['name']}{optional}"
            )
        param_str = ",\n".join(parts) + ")"

    if not params:
        return f"\ntypedef {ret}({callconv} *{tname})({param_str});\n"
    return f"\ntypedef {ret}({callconv} *{tname})(\n{param_str};\n"


def hook_params_flat(params):
    """Flat parameter list without SAL/qualifiers for hooks.h / hooks.c."""
    if not params:
        return "VOID"
    return ", ".join(f"{p['type']} {p['name']}" for p in params)


def hook_call_args(params):
    return ", ".join(p["name"] for p in params)


def hook_wrapper_name(func_name):
    return f"func_{func_name}"


def hooks_h_block(func_name, sig):
    ret = sig["ret_type"]
    params_str = hook_params_flat(sig["params"])
    wrapper_name = hook_wrapper_name(func_name)
    return (
        f"\n{ret} {wrapper_name}({params_str});\n#define {func_name} {wrapper_name}\n"
    )


def hooks_c_entry(func_name, sig, module, kind):
    macro = {
        "syscall": "DEFINE_SYSCALL_HOOK",
        "ntdll": "DEFINE_NTDLL_HOOK",
        "winapi": "DEFINE_WINAPI_HOOK",
    }[kind]
    values = [sig["ret_type"], func_name, func_name.upper()]
    if kind == "winapi":
        values.append(module_hash_macro(module))
    values.extend(
        [
            hash_define_name(func_name),
            f"({hook_params_flat(sig['params'])})",
            f"({hook_call_args(sig['params'])})",
        ]
    )
    body = ",\n    ".join(values)
    return f"\n#undef {func_name}\n{macro}(\n    {body})\n"


# --------------------------------------------------------------------------- #
# File mutators                                                                #
# --------------------------------------------------------------------------- #


def read(path):
    with open(path, "r") as f:
        return f.read()


def write(path, content):
    with open(path, "w") as f:
        f.write(content)


def insert_before_marker(content, marker_name, block):
    marker = f"/* add_hook:{marker_name} end */"
    index = content.find(marker)
    if index == -1:
        raise SystemExit(f"error: generated section marker '{marker}' is missing")
    before = content[:index].rstrip()
    after = content[index:]
    return before + "\n" + block.strip("\n") + "\n" + after


def add_module_hash(module):
    macro = module_hash_macro(module)
    content = read(HASHING_H)
    if re.search(rf"^#define\s+{re.escape(macro)}\b", content, re.MULTILINE):
        return

    value = compute_hash(module + ".dll")
    line = f"#define {macro} {format_hash(value)}"
    write(HASHING_H, insert_before_marker(content, "modules", line))
    print(f"  [+] hashing.h       ← {macro} = {format_hash(value)}")


def add_hash(func_name, hash_val, kind):
    hdef = hash_define_name(func_name)
    content = read(HASHING_H)

    if re.search(rf"^#define\s+{re.escape(hdef)}\b", content, re.MULTILINE):
        print(f"  [skip] {hdef} already in hashing.h")
        return

    new_line = f"#define {hdef} {format_hash(hash_val)}"
    write(HASHING_H, insert_before_marker(content, kind, new_line))
    print(f"  [+] hashing.h       ← {hdef} = {format_hash(hash_val)}")


def add_typedef(func_name, sig, kind):
    tname = func_name.upper()
    content = read(FUNCTIONDEFS_H)

    if f"*{tname})" in content:
        print(f"  [skip] {tname} typedef already in functiondefs.h")
        return

    block = typedef_block(func_name, sig)
    write(FUNCTIONDEFS_H, insert_before_marker(content, kind, block))
    print(f"  [+] functiondefs.h  ← typedef {tname}")


def add_hooks_h(func_name, sig, kind):
    content = read(HOOKS_H)
    wrapper_name = hook_wrapper_name(func_name)

    if re.search(rf"\b{re.escape(wrapper_name)}\s*\(", content):
        print(f"  [skip] {wrapper_name} already in hooks.h")
        return

    block = hooks_h_block(func_name, sig)
    write(HOOKS_H, insert_before_marker(content, kind, block))
    print(f"  [+] hooks.h         ← {wrapper_name}")


def add_hooks_c(func_name, sig, module, kind):
    content = read(HOOKS_C)

    if re.search(rf"\b{re.escape(func_name)}\s*,", content):
        print(f"  [skip] {func_name} already in hooks.c")
        return

    block = hooks_c_entry(func_name, sig, module, kind)
    write(HOOKS_C, insert_before_marker(content, kind, block))
    print(f"  [+] hooks.c         ← {func_name} ({kind})")


# --------------------------------------------------------------------------- #
# Entry point                                                                  #
# --------------------------------------------------------------------------- #


def parse_args():
    parser = argparse.ArgumentParser(description="Add a routed Windows API call")
    parser.add_argument("function_name")
    parser.add_argument(
        "--kind", choices=("syscall", "ntdll", "ntapi", "winapi"), required=True
    )
    parser.add_argument("--module", help="exporting DLL (auto-detected for WinAPIs)")
    parser.add_argument("--url", help="documentation page override")
    parser.add_argument(
        "--signature-file", help="read a C declaration instead of fetching docs"
    )
    args = parser.parse_args()

    if args.kind == "ntapi":
        args.kind = "ntdll"
    if args.kind in ("syscall", "ntdll"):
        if args.module and normalize_module(args.module) != "ntdll":
            parser.error(f"{args.kind} calls must use ntdll")
        args.module = "ntdll"
    elif args.module:
        args.module = normalize_module(args.module)

    return args


def main():
    args = parse_args()
    func_name = args.function_name
    module = args.module
    kind = args.kind
    print(f"Adding hook for: {func_name}")

    # 1. Signature and module
    if args.signature_file:
        print(f"  Reading signature from {args.signature_file} ...")
        sig_text = read(args.signature_file)
    elif kind == "winapi":
        url = args.url or find_winapi_url(func_name)
        print(f"  Fetching WinAPI signature from {url} ...")
        html = fetch_url(url)
        sig_text = extract_signature_text(html, func_name)
        if module is None:
            module = extract_winapi_module(html)
    else:
        url = args.url or f"https://ntdoc.m417z.com/{func_name.lower()}"
        print(f"  Fetching ntdll signature from {url} ...")
        html = fetch_url(url)
        sig_text = extract_signature_text(html, func_name)

    if module is None:
        raise SystemExit(
            "error: --module is required when a WinAPI signature file is used"
        )

    sig = parse_signature(sig_text, func_name)
    param_summary = ", ".join(f"{p['type']} {p['name']}" for p in sig["params"])
    print(f"  {sig['ret_type']} {sig['callconv']} {func_name}({param_summary})")

    # 2. Hashes
    print("  Computing hashes...")
    hash_val = compute_hash(func_name)
    print(f"  Hash: {format_hash(hash_val)}  |  Module: {module}  |  Kind: {kind}")

    # 3. Patch files
    print("  Updating files...")
    add_module_hash(module)
    add_hash(func_name, hash_val, kind)
    add_typedef(func_name, sig, kind)
    add_hooks_h(func_name, sig, kind)
    add_hooks_c(func_name, sig, module, kind)

    print("Done.")


if __name__ == "__main__":
    main()
