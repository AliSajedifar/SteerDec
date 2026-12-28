#!/usr/bin/env python3
"""Normalize the pinned producer's Windows-style MAVEN_OPTS quoting on POSIX.

This launcher changes no Maven argument, JVM option, source, plugin or artifact.
The real, unchanged distribution launcher is separately hash-bound.
"""
import hashlib, json, os, shlex, sys
from pathlib import Path

def require(condition, reason):
    if not condition:
        raise ValueError(reason)


adapter = Path(__file__).resolve()
data = adapter.with_suffix('.json').read_bytes()
require(adapter.stem == 'maven-posix-' + hashlib.sha256(data).hexdigest(), 'MAVEN_LAUNCHER_BINDING')
binding = json.loads(data)
require(hashlib.sha256(adapter.read_bytes()).hexdigest() == binding['integration_launcher']['sha256'],
        'MAVEN_POSIX_ADAPTER_DRIFT')
launcher=Path(binding['distribution_launcher'])
with launcher.open('rb') as stream:
    require(hashlib.file_digest(stream,'sha256').hexdigest() == binding['distribution_launcher_sha256'],
            'MAVEN_DISTRIBUTION_LAUNCHER_DRIFT')
options=shlex.split(os.environ.get('MAVEN_OPTS',''),posix=True)
# Maven's POSIX launcher word-splits this environment variable. Do not pretend
# that embedded whitespace in a JVM operand can survive that upstream boundary.
require(all(not any(c.isspace() for c in value) for value in options), 'UNSUPPORTED_WHITESPACE_IN_JVM_OPTION')
env=dict(os.environ,MAVEN_OPTS=' '.join(options))
os.execve(str(launcher),[str(launcher),*sys.argv[1:]],env)
