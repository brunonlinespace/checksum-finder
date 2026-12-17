"""Filename-extension scopes; no content sniffing or wildcard expansion."""
MODES = ('All files', 'Selective hashing', 'Selective indexing')

def extensions(values):
    if isinstance(values, str): values = values.split(',')
    if not isinstance(values, (list, tuple)): raise ValueError('Expected file extensions')
    result = []
    for value in values:
        if not isinstance(value,str): raise ValueError('Invalid file extension')
        value = value.strip().casefold()
        if not value: continue
        value = '.' + value.lstrip('.')
        if value == '.' or any(not part or any(c.isspace() or c in '/\\*?[]:<>|"' for c in part) for part in value[1:].split('.')):
            raise ValueError('Enter extensions such as .zip, .tar.gz (not paths or wildcards)')
        if value not in result: result.append(value)
    return tuple(result)

def scope(mode, values):
    if mode not in MODES: raise ValueError('Invalid file-type scope')
    exts = extensions(values)
    if mode != MODES[0] and not exts: raise ValueError('Enter at least one file extension for selective operation')
    return mode, exts

def matches(name, exts):
    return not exts or name.casefold().endswith(exts)
