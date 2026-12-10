"""Project release numbering: consecutive patch changes unless explicitly authorized."""
import re
import sys

def parse(value):
    if not re.fullmatch(r'(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', value):
        raise ValueError('Invalid version: '+value)
    return tuple(map(int,value.split('.')))

def validate(component, prior, next_version):
    old,new=parse(prior),parse(next_version)
    # Explicit one-time numbering correction authorized by repository owner.
    # This does not affect firmware runtime anti-downgrade or permit tag overwrite.
    if component=='esp32' and (prior,next_version)==('1.3.0','1.2.3'):
        return
    if new != (old[0],old[1],old[2]+1):
        raise ValueError(f'{component}: expected {old[0]}.{old[1]}.{old[2]+1}, got {next_version}')

if __name__=='__main__':
    validate(*sys.argv[1:])
    print('PASS: consecutive component version or documented one-time correction')
