#!/usr/bin/env python3
"""Verify the registered Maven distribution and launch its unmodified POSIX script.

This module also runs as a standalone copy inside a preparation. The copy's
name binds its configuration, and the Java bridge pins the executable bytes.
"""
import hashlib
from io import BytesIO
import json
import os
from pathlib import Path
import shlex
import sys
from zipfile import ZipFile


VERSION = '3.9.16'
ARCHIVE = f'apache-maven-{VERSION}-bin.zip'
PREFIX = f'apache-maven-{VERSION}/'
TREES = ('bin', 'boot', 'lib', 'conf')
BINDING = 'MAVEN_DISTRIBUTION.json'
SETTINGS = b'<settings xmlns="http://maven.apache.org/SETTINGS/1.2.0"></settings>\n'
RETAINED = (ARCHIVE, BINDING, 'settings.xml', 'global-settings.xml')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def identity(data):
    return dict(bytes=len(data), sha256=hashlib.sha256(data).hexdigest())


def canonical(value):
    return (json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(',', ':')) + '\n').encode()


def archive_members(data, registered):
    """Only parse bytes already matched to the release's raw-kit member."""
    require(identity(data) == registered, 'UNREGISTERED_MAVEN_ARCHIVE')
    members = {}
    with ZipFile(BytesIO(data)) as archive:
        for entry in archive.infolist():
            name = entry.filename.removeprefix(PREFIX)
            if entry.is_dir() or name.split('/')[0] not in TREES:
                continue
            require(entry.filename.startswith(PREFIX) and name not in members and
                    all(p not in ('', '.', '..') for p in name.split('/')), 'MAVEN_ARCHIVE_LAYOUT')
            members[name] = identity(archive.read(entry))
    require('bin/mvn' in members and {k.split('/')[0] for k in members} == set(TREES),
            'INCOMPLETE_MAVEN_ARCHIVE')
    return members


def installed(home, members):
    """Check all execution trees, including extensions, configuration and boot JARs."""
    require(home.resolve(strict=True) == home, 'MAVEN_HOME_REDIRECTED')
    found = set()
    for name in TREES:
        folder = home/name
        require(folder.is_dir() and not folder.is_symlink(), 'MAVEN_DIRECTORY_CHANGED: ' + name)
        for path in folder.rglob('*'):
            key = path.relative_to(home).as_posix()
            require(not path.is_symlink(), 'MAVEN_LINKED_MEMBER: ' + key)
            if path.is_dir():
                continue
            require(path.is_file() and key in members and identity(path.read_bytes()) == members[key],
                    'MAVEN_INSTALLED_MEMBER_CHANGED: ' + key)
            found.add(key)
    require(found == members.keys(), 'MAVEN_INSTALLED_MEMBERS_MISSING')
    require(os.access(home/'bin/mvn', os.X_OK), 'MAVEN_LAUNCHER_NOT_EXECUTABLE')


def direct(out, launcher, registered, adapter):
    return dict(executable=str(launcher), executableSha256=adapter['sha256'],
                distributionArchive=str(out/ARCHIVE), distributionSha256=registered['sha256'],
                userSettings=str(out/'settings.xml'), globalSettings=str(out/'global-settings.xml'),
                userSettingsSha256=identity(SETTINGS)['sha256'], globalSettingsSha256=identity(SETTINGS)['sha256'],
                distributionProvenance='WRAPPER_DECLARED')


def configure(out, home, archive, registered, adapter):
    """Accept relocated copies. The wrapper requires the canonical archive basename."""
    home, archive = home.resolve(strict=True), archive.resolve(strict=True)
    data = archive.read_bytes()
    members = archive_members(data, registered)
    installed(home, members)
    launcher_bytes = Path(__file__).read_bytes()
    require(identity(launcher_bytes)['sha256'] == adapter, 'UNREGISTERED_MAVEN_ADAPTER')
    binding = canonical(dict(schema='steerdec-maven-distribution-v1', selected_archive=str(archive),
        registered_archive=registered, distribution_launcher=str(home/'bin/mvn'), members=members,
        integration_launcher=identity(launcher_bytes)))
    launcher = out/('maven-posix-' + identity(binding)['sha256'] + '.py')
    (out/ARCHIVE).write_bytes(data)
    (out/BINDING).write_bytes(binding)
    launcher.write_bytes(launcher_bytes)
    launcher.chmod(0o755)
    for name in ('settings.xml', 'global-settings.xml'):
        (out/name).write_bytes(SETTINGS)
    return direct(out, launcher, registered, identity(launcher_bytes))


def verify(out, config, registered, adapter, *, live=False):
    """Rebuild the distribution identities from retained, independently pinned bytes."""
    data = (out/BINDING).read_bytes()
    binding = json.loads(data)
    launcher = out/('maven-posix-' + identity(data)['sha256'] + '.py')
    for member in (*RETAINED, launcher.name):
        require((out/member).resolve(strict=True) == out/member, 'REDIRECTED_MAVEN_MEMBER: ' + member)
    actual = identity(launcher.read_bytes())
    require(actual['sha256'] == adapter and binding['integration_launcher'] == actual,
            'MAVEN_POSIX_ADAPTER_DRIFT')
    members = archive_members((out/ARCHIVE).read_bytes(), registered)
    mvn = Path(binding['distribution_launcher'])
    expected = dict(schema='steerdec-maven-distribution-v1', selected_archive=binding['selected_archive'],
                    registered_archive=registered, distribution_launcher=str(mvn), members=members,
                    integration_launcher=actual)
    require(mvn.is_absolute() and mvn.parts[-2:] == ('bin', 'mvn') and
            Path(binding['selected_archive']).is_absolute() and data == canonical(expected),
            'MAVEN_DISTRIBUTION_BINDING')
    require(config == direct(out, launcher, registered, actual) and
            all((out/name).read_bytes() == SETTINGS for name in ('settings.xml', 'global-settings.xml')),
            'MAVEN_DIRECT_CONFIGURATION')
    if live:
        installed(mvn.parents[1], members)
    return mvn


def main():
    adapter = Path(__file__).resolve()
    out = adapter.parent
    data = (out/BINDING).read_bytes()
    require(adapter.stem == 'maven-posix-' + identity(data)['sha256'], 'MAVEN_LAUNCHER_BINDING')
    binding = json.loads(data)
    registered = binding['registered_archive']
    integration = binding['integration_launcher']
    config = direct(out, adapter, registered, integration)
    launcher = verify(out, config, registered, integration['sha256'], live=True)
    options = shlex.split(os.environ.get('MAVEN_OPTS', ''), posix=True)
    # Maven word-splits these operands. Preserve the Java bridge's argument list.
    require(all(not any(c.isspace() for c in value) for value in options), 'UNSUPPORTED_WHITESPACE_IN_JVM_OPTION')
    env = dict(os.environ, MAVEN_OPTS=' '.join(options), MAVEN_SKIP_RC='1')
    os.execve(str(launcher), [str(launcher), *sys.argv[1:]], env)


if __name__ == '__main__':
    main()
