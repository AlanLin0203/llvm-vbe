#!/usr/bin/env python3
"""Check exact global and function rules against a set of LLVM 14 modules."""

import argparse
from collections import defaultdict
from pathlib import Path
import re
import subprocess
import sys


SYMBOL = r'(?P<name>"(?:\\[0-9a-fA-F]{2}|[^"\\])*"|[-A-Za-z$._][-A-Za-z$._0-9]*)'
FUNCTION = re.compile(rf'^define .+?@{SYMBOL}\s*\(')
GLOBAL = re.compile(
    rf'^@{SYMBOL}\s*=\s*(?P<qualifiers>.*?)(?<!\S)(?P<kind>global|constant|alias|ifunc)\s')
RULES = {'global': 'global', 'little': 'global', 'func': 'function', 'func-little': 'function'}


def decode_name(name):
    if not name.startswith('"'):
        return name
    quoted = name[1:-1].encode('utf-8', errors='surrogateescape')
    return re.sub(rb'\\([0-9a-fA-F]{2})', lambda value: bytes([int(value[1], 16)]), quoted).decode(
        'utf-8', errors='surrogateescape')


def read_rules(path):
    with path.open(encoding='utf-8', errors='surrogateescape') as stream:
        for number, line in enumerate(stream, 1):
            if line.lstrip().startswith('#'):
                continue
            fields = line.split(None, 2)
            if len(fields) >= 2 and fields[0] in RULES and not fields[1].startswith('#'):
                yield number, fields[0], fields[1]


def read_symbols(opt, path, symbols):
    # Round-trip assembly and bitcode through LLVM so definitions have the same layout.
    ir = subprocess.check_output([opt, '-S', str(path.resolve()), '-o', '-'],
                                 encoding='utf-8', errors='surrogateescape')
    module = path.resolve()
    for line in ir.splitlines():
        if match := FUNCTION.match(line):
            symbols['function'][decode_name(match['name'])].add(module)
        elif ((match := GLOBAL.match(line))
              and match['kind'] in ('global', 'constant')
              and {'external', 'extern_weak'}.isdisjoint(match['qualifiers'].split())):
            symbols['global'][decode_name(match['name'])].add(module)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('regions', type=Path, help='region rule file')
    parser.add_argument('modules', nargs='+', type=Path, help='all relevant pre-pass .ll or .bc modules')
    parser.add_argument('--opt', default='opt-14', help='path to LLVM 14 opt (default: opt-14)')
    parser.add_argument('--strict', action='store_true',
                        help='exit nonzero for unmatched or ambiguous exact rules')
    args = parser.parse_args()

    symbols = {'global': defaultdict(set), 'function': defaultdict(set)}
    try:
        rules = list(read_rules(args.regions))
        for path in args.modules:
            read_symbols(args.opt, path, symbols)
    except (OSError, subprocess.CalledProcessError) as error:
        parser.exit(2, f'check_region_symbols: {error}\n')

    unmatched = ambiguous = 0
    level = 'error' if args.strict else 'warning'
    for number, kind, name in rules:
        scope = RULES[kind]
        matches = symbols[scope][name]
        if len(matches) == 1:
            continue
        if not matches:
            unmatched += 1
            message = f'no LLVM {scope} match for {kind} {name!r}'
        else:
            ambiguous += 1
            modules = ', '.join(str(path) for path in sorted(matches))
            message = f'{kind} {name!r} matches multiple LLVM {scope} definitions: {modules}'
        print(f'{args.regions}:{number}: {level}: {message}', file=sys.stderr)
    print(f'Checked {len(rules)} exact rules in {len(args.modules)} module(s): '
          f'{unmatched} unmatched, {ambiguous} ambiguous')
    return int(args.strict and (unmatched > 0 or ambiguous > 0))


if __name__ == '__main__':
    sys.exit(main())
