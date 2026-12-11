"""Import or finish independently selected, per-model Sol-C test runs."""
import json
import math
import statistics
from pathlib import Path

DOMAINS = ('alfworld', 'dbbench', 'webshop', 'osbench')
MODELS = ('Qwen3-4B-Instruct-2507', 'Qwen3-8B', 'Llama-3.1-8B-Instruct')
ROOT = Path(__file__).resolve().parents[1]


def read(path):
    return json.loads(path.read_text())


def json_lines(path):
    with path.open() as handle:
        return [json.loads(line) for line in handle if line.strip()]


def identity(row):
    return str(row['task_id']), row['trial'], row['seed']


def load_study(folder, evaluate=False):
    """A study index points to native workspaces; API secrets stay in the environment."""
    import yaml
    config = folder / 'experiment.yaml'
    cfg = yaml.safe_load(config.read_text())
    domain = cfg['domain'].lower()
    model = cfg['benchmark']['model']['name'].split('/')[-1]
    model = next((m for m in MODELS if m.lower() == model.lower()), None)
    if model is None or domain not in DOMAINS or cfg['optimizer']['model'] != 'gpt-6.1-sol' or cfg['scale']['mode'] != 'C':
        raise ValueError(f'{folder}: expected a supported solver and GPT-6.1-Sol / C')
    records = folder / cfg.get('output', 'runs')
    pending = dict(model=model, domain=domain, phase='搜索或验证中', percent=None)
    seal_path = records / 'training-seal.json'
    selection_path = records / 'validation-selection.json'
    if not seal_path.exists() or not selection_path.exists():
        return pending
    seal, selection = read(seal_path), read(selection_path)
    best = selection['selected']
    metric = selection['metric']
    scores = selection['scores']
    if (cfg.get('optimizer',{}).get('effort','high')!='high' or
            cfg.get('validation_schedule')!='final-shortlist' or metric not in ('strict_success','mean_reward')):
        raise ValueError(f'{folder}: unexpected selection protocol')
    if best != seal['best'] or scores[best][metric] != max(x[metric] for x in scores.values()):
        raise ValueError(f'{folder}: validation and sealing records disagree')
    if best not in seal['test_targets']:
        return dict(pending, phase='已封存，待测试环境')
    manifest = json_lines(folder / cfg['benchmark']['test'])
    expected = {identity(r) for r in manifest}
    official = {identity(r) for r in json_lines(ROOT / 'configs/frozen' / domain / 'test.jsonl')}
    if len(expected) != len(manifest) or expected not in (official, {k for k in official if k[1] == 0}):
        raise ValueError(f'{folder}: unexpected test manifest')
    if evaluate:
        from astra_evolve.project import Project
        Project(config).evaluate(best, 'test')
    path = records / 'evaluations' / best / 'test' / 'episodes.jsonl'
    valid = {}
    for row in json_lines(path) if path.exists() else []:
        key = identity(row)
        if key not in expected or key in valid:
            raise ValueError(f'{path}: unexpected or duplicate episode')
        if row.get('valid') is True:
            if isinstance(row['score'], bool) or not math.isfinite(row['score']):
                raise ValueError(f'{path}: invalid score')
            valid[key] = row['score'] >= 1
    result = dict(pending, phase=f'终测 {len(valid)}/{len(expected)}', checkpoint=best,
                  validation_metric=metric, validation_score=scores[best][metric])
    if set(valid) == expected:
        rates = [100 * statistics.mean(value for (_, t, _), value in valid.items() if t == trial)
                 for trial in sorted({k[1] for k in valid})]
        result.update(percent=statistics.mean(rates), phase='已完成')
    # The shortlist is observed at selection time; its points identify candidate versions.
    result['validation'] = [(v, 100*x[metric]) for v,x in scores.items()]
    result['selected'] = best
    return result


def collect(index, evaluate=False):
    if index is None:
        return {}
    found = {}
    for entry in read(index)['workspaces']:
        result = load_study((index.parent / entry).resolve(), evaluate)
        key = result['model'], result['domain']
        if key in found:
            raise ValueError(f'Duplicate model/domain {key}; keep independent seeds in separate reports')
        found[key] = result
    return found


def replay_release(destination, domains):
    """Retest released 4B programs without replacing the cited source scores."""
    import os
    import subprocess
    import sys
    from dsh_evolve.cli import initialize
    from astra_evolve.project import Project
    import yaml

    results = {}
    for domain in domains:
        artifact = ROOT / 'artifacts' / domain
        if not (artifact / 'composition.json').is_file():
            results[domain] = '仓库仅公开题单'
            continue
        folder = destination / domain
        config = folder / 'experiment.yaml'
        if not config.exists():
            folder.parent.mkdir(parents=True, exist_ok=True)
            initialize(folder, 'frozen/'+domain, os.getenv('HOOK_ASSETS_'+domain.upper()))
        cfg = yaml.safe_load(config.read_text())
        if cfg['mode'] != 'frozen' or cfg['benchmark']['model']['name'] != MODELS[0] or cfg['domain'].lower() != domain:
            raise ValueError(f'{folder}: expected the released frozen profile')
        # Verify the frozen files before reusing a named output directory.
        for path in artifact.rglob('*'):
            if path.is_file() and path.suffix in ('.mjs', '.json') and path.name != 'evaluation.json':
                if path.read_bytes() != (folder / 'baseline' / path.relative_to(artifact)).read_bytes():
                    raise ValueError(f'{folder}: checkpoint differs from the released program')
        if (folder / cfg['benchmark']['test']).read_bytes() != (ROOT/'configs/frozen'/domain/'test.jsonl').read_bytes():
            raise ValueError(f'{folder}: test manifest differs from the released profile')
        if not (folder / 'runtime/node_modules').is_dir():
            subprocess.run([sys.executable,'-m','dsh_evolve','setup',str(config)],check=True)
        project = Project(config)
        project.evaluate('baseline','test')
        results[domain] = 100 * statistics.mean(r['score'] >= 1 for r in project.rows('baseline','test'))
    return results
