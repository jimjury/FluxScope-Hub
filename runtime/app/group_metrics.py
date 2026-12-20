"""Metrics over original scored samples; each independent group has equal weight."""
import math


def aggregate(points, selection):
    groups = {}
    for p in points:
        if not p.get('is_scored'):
            continue
        key = p['group']
        if key not in selection:
            raise ValueError('Result contains an unselected group')
        error, truth = float(p['error']), float(p['truth'])
        if not math.isfinite(error) or not math.isfinite(truth):
            raise ValueError('Invalid scored sample')
        t = groups.setdefault(key, [0., 0., 0., 0])
        t[0] += error * error
        t[1] += abs(error)
        # Worker outputs and truth are already in percent; original denominator
        # floor 1e-8 in ratio units is thus 1e-6 here.
        t[2] += abs(error) / max(abs(truth), 1e-6) * 100
        t[3] += 1
    values = {key: {'scored': n, 'RMSE': math.sqrt(sq/n), 'MAE': ae/n, 'MAPE': pe/n}
              for key, (sq, ae, pe, n) in groups.items()}
    metrics = {name: sum(v[name] for v in values.values())/len(values) if values else None
               for name in ['RMSE', 'MAE', 'MAPE']}
    return dict(metrics, scored=sum(v['scored'] for v in values.values()),
                group_metrics=values, group_selection=selection, aggregation='group_macro')
