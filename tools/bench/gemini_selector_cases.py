"""Materialize the development controls and unopened holdouts for the CNF selector."""
import argparse
import json
from pathlib import Path
from random import Random
import subprocess

from frobenius import ROOT, sha256
from frobenius_fresh import instance, permute_cnf
from post_release_cases import shuffle_cnf

OUT = ROOT / 'results/gemini-followup/selector-inputs'
GENERATOR = ROOT / 'results/post-release/inputs/generator/generate'


def entry(file, **metadata):
    return dict(metadata, path=file.relative_to(ROOT).as_posix(), unpacked_sha256=sha256(file))


def save(name, cases):
    target = OUT / f'{name}.json'
    written = json.dumps(cases, indent=2) + '\n'
    if target.exists() and target.read_text() != written:
        raise ValueError(f'Materialized cases differ from {target}')
    target.write_text(written)
    print(name, len(cases), sha256(target), flush=True)


def rename(case, source, case_id, seed):
    path = OUT / f'{case_id}.cnf'
    mapping = permute_cnf(source, path, seed)
    primary = [mapping[var - 1] for var in case['primary_variables']]
    return entry(path, **dict(case, id=case_id, primary_variables=primary, permutation_seed=seed))


def development():
    known = {}
    for path in ('benchmarks/post-release/holdout.json', 'benchmarks/frontier32/holdout.json'):
        known.update((case['id'], case) for case in json.loads((ROOT/path).read_text()))
    for case_id, seeds in (
            ('h12-middle-935802-shuffled', (230121, 230122)),
            ('h22-early-935805-shuffled', (230221, 230222)),
            ('h26-early-918401-shuffled', (230261, 230262))):
        case = known[case_id]
        source = ROOT / case['path']
        assert sha256(source) == case['unpacked_sha256']
        yield case
        for seed in seeds:
            yield rename(case, source, f'{case_id}-mapped-{seed}', seed)


def generate_sha(generator, case, aig, cnf):
    subprocess.run([generator, case['fixed_message'], ','.join(map(str, case['bits'])),
                    case['digest'], aig, cnf], check=True)


def heldout(generator):
    for width, seed, third in ((14, 463721, 1), (24, 463722, 0)):
        base = instance(width, seed, third, 'holdout')
        task = f'gemini-{width}-{seed}'
        base.update(task=task, family='sha256', format='cnf', expected='SAT', primary_variables=list(range(1, width + 1)))
        aig, cnf = (OUT / f'{task}.{suffix}' for suffix in ('aig', 'cnf'))
        generate_sha(generator, base, aig, cnf)
        yield entry(cnf, **dict(base, id=task))
        shuffled = OUT / f'{task}-shuffled.cnf'
        shuffle_cnf(cnf, shuffled, seed + 10000)
        shuffle = entry(shuffled, **dict(base, id=task+'-shuffled'))
        yield shuffle
        yield rename(shuffle, shuffled, task+'-shuffled-renamed', seed + 20000)


def ordinary():
    for name, width, seed in (('random-3', 3, 587031), ('random-4', 4, 587032),
                               ('parity', 0, 587033), ('mixed-parity', 0, 587034)):
        variables = 8192
        rng = Random(seed)
        clauses = [[-1], [-2]]
        if not width:
            for group in range(2400):
                pins = (*rng.sample(range(3, 4097), 2), 4097 + group)
                clauses.extend([[-var if mask & (1 << pin) else var for pin, var in enumerate(pins)]
                                for mask in (1, 2, 4, 7)])
        if width or name == 'mixed-parity':
            for _ in range(22000 if width else 3000):
                pins = rng.sample(range(3, variables + 1), width or 3)
                signed = [var if rng.randrange(2) else -var for var in pins]
                signed[0] = -pins[0]
                clauses.append(signed)
            for _ in range(900):
                a, b = rng.sample(range(3, variables + 1), 2)
                clauses.append([-a, b])
        rng.shuffle(clauses)
        path = OUT / f'{name}.cnf'
        with path.open('w') as out:
            out.write(f'p cnf {variables} {len(clauses)}\n')
            for clause in clauses:
                out.write(' '.join(map(str, clause)) + ' 0\n')
        yield entry(path, id=name, task=name, expected='SAT', seed=seed)


def confirmation(generator, target):
    target.mkdir(parents=True, exist_ok=True)
    cases = []
    for width, seed, tercile in ((27, 179113, 1), (29, 179114, 0)):
        family = f'closed-{width}-{seed}'
        base = instance(width, seed, tercile, 'holdout')
        aig, cnf, shuffled, renamed = (target / (family + suffix)
                                      for suffix in ('.aig', '.cnf', '-shuffle.cnf', '-rename.cnf'))
        generate_sha(generator, base, aig, cnf)
        shuffle_cnf(cnf, shuffled, seed + 10000)
        mapping = permute_cnf(shuffled, renamed, seed + 20000)
        pins = list(range(1, width + 1))
        variants = ((aig, 'aig', {}), (cnf, 'cnf', {'primary_variables': pins}),
                    (shuffled, 'shuffle', {'primary_variables': pins, 'permutation_seed': seed + 10000}),
                    (renamed, 'rename', {'primary_variables': [mapping[pin - 1] for pin in pins],
                                         'permutation_seed': seed + 20000}))
        for path, label, transform in variants:
            cases.append(dict(base, id=f'{family}-{label}', format=path.suffix[1:],
                              path=path.relative_to(ROOT).as_posix(), expected='SAT',
                              unpacked_sha256=sha256(path), **transform))
    manifest = target / 'manifest.json'
    if manifest.is_file() and json.loads(manifest.read_text()) != cases:
        raise ValueError(f'Materialized cases differ from {manifest}')
    manifest.write_text(json.dumps(cases, indent=2) + '\n')
    print('confirmation', len(cases), sha256(manifest), flush=True)


if __name__ == '__main__':
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument('--generator', type=Path, default=GENERATOR, help='compiled post-release SHA generator')
    cli.add_argument('--confirmation', action='store_true', help='materialize the two combined-confirmation families')
    args = cli.parse_args()
    if args.confirmation:
        confirmation(args.generator.resolve(), OUT.parent / 'final-fresh-inputs')
        raise SystemExit
    OUT.mkdir(parents=True, exist_ok=True)
    save('development', list(development()))
    save('ordinary', list(ordinary()))
    save('holdout', list(heldout(args.generator.resolve())))
