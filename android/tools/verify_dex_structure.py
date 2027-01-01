"""Check final APK class inheritance access and instrumentation shared type linkage."""
from pathlib import Path
import struct
import sys
import zipfile


def read_apk(path):
    definitions = {}
    references = set()
    with zipfile.ZipFile(path) as archive:
        for name in archive.namelist():
            if not (name.startswith('classes') and name.endswith('.dex')):
                continue
            data = archive.read(name)
            assert data.startswith(b'dex\n'), 'Expected standard DEX'
            uint = lambda offset: struct.unpack_from('<I', data, offset)[0]
            strings = []
            for index in range(uint(0x38)):
                offset = uint(uint(0x3c) + index * 4)
                while data[offset] & 128:
                    offset += 1
                offset += 1
                strings.append(data[offset:data.index(b'\0', offset)].decode('utf-8', errors='replace'))
            types = [strings[uint(uint(0x44) + index * 4)] for index in range(uint(0x40))]
            references.update(value.lstrip('[') for value in types if value.lstrip('[').startswith('L'))
            for index in range(uint(0x60)):
                offset = uint(0x64) + index * 32
                type_index, flags, parent_index, interfaces = struct.unpack_from('<4I', data, offset)
                bases = [] if parent_index == 0xffffffff else [types[parent_index]]
                if interfaces:
                    bases.extend(types[struct.unpack_from('<H', data, interfaces + 4 + n * 2)[0]] for n in range(uint(interfaces)))
                assert types[type_index] not in definitions, 'Duplicate DEX class'
                definitions[types[type_index]] = flags, bases
    assert definitions, 'No class definitions'
    return definitions, references


def inaccessible(definitions):
    return [(name, parent) for name, (_, bases) in definitions.items() for parent in bases
            if parent in definitions and not definitions[parent][0] & 1
            and name.rsplit('/', 1)[0] != parent.rsplit('/', 1)[0]]


if __name__ == '__main__':
    app, _ = read_apk(Path(sys.argv[1]))
    tests, references = read_apk(Path(sys.argv[2]))
    assert not set(app).intersection(tests), 'Shared classes duplicated into test APK'
    combined = app | tests
    invalid = inaccessible(app) + inaccessible(combined)
    missing = sorted(name for name in references - combined.keys()
                     if name.startswith(('Landroidx/', 'Lcom/fluxscope/', 'Lokhttp3/', 'Lokio/', 'Lkotlinx/')))
    assert not invalid, f'Inaccessible inheritance: {invalid}'
    assert not missing, f'Missing shared test types: {missing}'
    print('Final APK DEX: inheritance access and shared instrumentation type linkage PASS')
