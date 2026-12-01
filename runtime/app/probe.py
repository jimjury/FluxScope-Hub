"""Executed by the Python interpreter selected in the interface."""
import importlib
import json
import platform
import sys


def main():
    result = {'python': sys.executable, 'version': platform.python_version(), 'packages': {}, 'cuda': False}
    for name in ['numpy', 'pandas', 'torch', 'psutil', 'openpyxl', 'pyarrow', 'onnxruntime', 'scipy']:
        try:
            mod = importlib.import_module(name)
            result['packages'][name] = getattr(mod, '__version__', 'available')
            if name == 'torch':
                result['cuda'] = mod.cuda.is_available()
                if result['cuda']:
                    result['gpu'] = mod.cuda.get_device_name(0)
        except Exception as exc:
            result['packages'][name] = 'missing: ' + str(exc)[:160]
    print(json.dumps(result, ensure_ascii=True))


if __name__ == '__main__':
    main()
