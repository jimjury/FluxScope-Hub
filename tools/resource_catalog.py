"""Bounded authenticated catalog summaries; no file manifests or experimental arrays."""
import re


def profile(value):
    metadata = value.get('metadata')
    raw = value['task_profile'] if 'task_profile' in value else metadata.get('task_profile') if isinstance(metadata, dict) else None
    if raw is None:
        return 'soc'  # Compatibility with the original untagged catalog.
    value = raw.get('id') if isinstance(raw, dict) else raw
    return value if isinstance(value, str) and re.fullmatch(r'[a-z][a-z0-9_-]{0,47}', value) else 'unclassified'


def summaries(catalog):
    models = {m.get('original_id', m['id']): m for m in catalog.get('models', [])}
    result = []
    for category in ('datasets', 'models', 'weights'):
        for item in catalog.get(category, []):
            parent = models.get(item.get('model_id'), {}) if category == 'weights' else {}
            row = {k: item[k] for k in ('id', 'original_id', 'name', 'collection', 'dataset_name', 'temperature', 'condition', 'kind', 'browser_status', 'version') if k in item}
            row['category'] = category
            row['task_profile'] = profile(item if 'task_profile' in item or not parent else parent)
            task = item.get('task_profile') or parent.get('task_profile')
            if isinstance(task, dict) and isinstance(task.get('label'), str):
                row['task_label'] = task['label'][:192]
            if parent.get('name'):
                row['model_name'] = parent['name']
            result.append(row)
    return result


def chunks(rows, encode, limit=200, byte_limit=48*1024):
    """Bound by actual bytes as well as item count, including long multilingual names."""
    result = []
    current = []
    size = 2
    for row in rows:
        length = len(encode(row)) + 1
        if length > byte_limit:
            raise ValueError('Catalog summary exceeds transport limit')
        if current and (len(current) >= limit or size + length > byte_limit):
            result.append(current)
            current, size = [], 2
        current.append(row)
        size += length
    if current or not result:
        result.append(current)
    return result
