"""Read the fresh Java intake contract from sealed files, independent of the live checkout."""
from collections import Counter
from pathlib import Path
import maven_posix
import posixpath
import re
from urllib.parse import unquote, urlsplit

from global_k54.common import read, require, sha


# Java String.compareTo and String.length use UTF-16 code units. The stable
# identifier and manifest framing instead specifies lengths in UTF-8 bytes.
def java_key(text):
    return text.encode('utf-16-be')


def segment(name, text):
    return f'{name}={len(text.encode("utf-8"))}:{text}'


def sequence(items):
    return '|'.join([f'n={len(items)}', *(segment(i, value) for i, value in enumerate(items))])


def framed_hash(domain, body):
    return sha((domain + '\n' + body).encode('utf-8'))


def identifier(kind, **fields):
    key = ['m2m-id-v1', segment('kind', kind)]
    key.extend(segment(name, fields[name]) for name in sorted(fields))
    return kind + ':' + framed_hash('identity-scheme=m2m-id-v1', '|'.join(key))


def relative(value):
    """Match IntakePaths on the POSIX bridge, including the repository root."""
    path = value.replace('\\', '/')
    if path == '.':
        return path
    normalized = posixpath.normpath(path)
    require(path.strip() and not path.startswith(('/', '../')) and '/../' not in path and
            normalized not in ('.', '..') and '\0' not in path, 'INVALID_INTAKE_PATH')
    return normalized


def declarations(cfg):
    roots = sorted({relative(row['path']) for row in cfg['roots']}, key=java_key)
    excluded = {relative(p) for p in cfg['exclusions']}
    require('.' not in excluded, 'Cannot exclude the entire repository from production intake')
    # SourceInventoryBuilder measures the literal "." as one UTF-16 unit.
    # An equal-length nested name can lose to it in sorted encounter order.
    if '.' in roots:
        ambiguous = [p for p in roots if java_key(p) > java_key('.') and len(java_key(p)) == 2]
        require(not ambiguous, 'Ambiguous one-character production root alongside "." in the pinned Java '
                'inventory. Choose unambiguous production roots: ' + str(ambiguous))
    return roots, excluded


def contains(root, path):
    """Both arguments are normalized repository-relative paths."""
    return root == '.' or path == root or path.startswith(root + '/')


def rules(cfg):
    """PrepareCheckout passes SourceRootSpec paths but original exclusions to ScopeRule."""
    version = 'additional-java-engineering-v1'
    require(cfg['roots'] and all(row['role'] == 'PRODUCTION' for row in cfg['roots']), 'RAW_PRODUCTION_ROOTS')
    rows = [dict(pathPrefix=relative(row['path']), inclusion='INCLUDED', role=row['role'],
                 reason='Owner-adopted application root; authored source retained') for row in cfg['roots']]
    rows.extend(dict(pathPrefix=p.replace('\\', '/').removeprefix('./').rstrip('/'), inclusion='EXCLUDED',
                     role='UNKNOWN', reason='Owner-declared excluded path') for p in cfg['exclusions'])
    rows.sort(key=lambda r: (-len(java_key(r['pathPrefix'])), java_key(r['pathPrefix'])))
    # The checksum uses a separate unsigned UTF-8 tuple order.
    tuples = [(r['pathPrefix'], r['inclusion'], r['role'], r['reason']) for r in rows]
    names = ('path', 'inclusion', 'role', 'reason')
    canonical = ['|'.join(segment(k, v) for k, v in zip(names, values)) for values in sorted(tuples)]
    checksum = framed_hash('m2m-scope-manifest-v1', segment('version', version) + '|' + sequence(canonical))
    return dict(version=version, rules=rows, checksum=checksum)


def manifest_hash(domain, entries, fields):
    items = ['\0'.join(str(row[key]) for key in fields) for row in entries]
    return framed_hash(domain, sequence(items))


# SourceInventoryBuilder orders these exclusions. An explicit exclusion and
# a file outside all roots can have the same terminal but different authority.
EXCLUDED = (
    ('EXCLUDED_TEST', {'test', 'tests'}),
    ('EXCLUDED_GENERATED', {'generated', 'target', 'build'}),
    ('EXCLUDED_OPERATIONAL', {'ops', 'operational', 'infrastructure'}),
    ('EXCLUDED_DORMANT', {'dormant', 'inactive', 'archive'}),
    ('EXCLUDED_SHARED_OR_AUXILIARY', {'example', 'examples', 'sample', 'samples', 'vendor', 'shared'}),
)


def inventory(cfg, snapshot):
    """Reconstruct admitted Java paths, longest-root ownership and the frozen IDs."""
    entries = snapshot['entries']
    paths = [row['path'] for row in entries]
    require(paths and paths == sorted(set(paths), key=java_key) and
            all(relative(p) == p for p in paths) and snapshot['cleanWorktree'] is True and
            snapshot['repositoryKey'] == cfg['repository_key'] and snapshot['commit'] == cfg['commit'] and
            snapshot['gitTree'] == cfg['tree'], 'RAW_SNAPSHOT_IDENTITY')
    content = manifest_hash('m2m-real-project-content-manifest-v1', entries,
                            ('path', 'gitMode', 'gitObjectId', 'byteLength', 'sha256'))
    sid = identifier('snapshot', repository=cfg['repository_key'], revision=cfg['commit'],
                     submodules=snapshot['submoduleStateHash'], manifest=content)
    require(content == snapshot['contentManifestHash'] and sid == snapshot['snapshotId'], 'RAW_SNAPSHOT_HASH')
    unit = identifier('unit', snapshot=sid, buildSystem='MAVEN', modulePath='')
    roots = {}
    declared, excluded = declarations(cfg)
    for path in declared:
        roots[path] = identifier('root', unit=unit, path='' if path == '.' else path,
                                 role='PRODUCTION', origin='DECLARED_BUILD')
    selected, decisions = [], []
    for row in entries:
        path = row['path']
        if not path.endswith('.java'):
            continue
        removed = any(contains(p, path) for p in excluded)
        owners = [p for p in roots if contains(p, path)]
        if removed or not owners:
            segments = set(path.lower().split('/'))
            terminal = next((name for name, labels in EXCLUDED if labels & segments), 'UNSUPPORTED_SOURCE_ROLE')
            reason = 'authority-excluded-path' if removed else 'git-discovery-outside-authority-roots'
            decisions.append(dict(path=path, terminal=terminal, authorityBasis=reason))
            continue
        owner = max(owners, key=lambda p: len(java_key(p)))
        decisions.append(dict(path=path, terminal='ADMITTED_PRODUCTION',
                              authorityBasis='authority-root:' + owner + ':PRODUCTION'))
        selected.append(dict(sourceId=identifier('file', root=roots[owner], path=path), path=path,
                             sourceRootPath=owner, role='PRODUCTION', encoding='UTF-8',
                             byteLength=row['byteLength'], contentSha256=row['sha256']))
    require(selected, 'EMPTY_PRODUCTION_INVENTORY')
    checksum = manifest_hash('m2m-real-project-source-inventory-v1', selected,
        ('sourceId', 'path', 'sourceRootPath', 'role', 'encoding', 'byteLength', 'contentSha256'))
    return unit, roots, dict(entries=selected, manifestHash=checksum), decisions


def verify_maven(out, direct, *, live=False):
    from release_view import marker, raw_contract
    registered = raw_contract()['members'][maven_posix.ARCHIVE]
    adapter = read(marker('workflow_intake'))['files']['maven_posix.py']
    maven_posix.verify(out, direct, registered, adapter, live=live)


def verify_build(out, cfg, authority, unit, roots):
    data = authority['project_intake']
    meta = out/'intake'
    classpath = read(meta/'compile-classpath.json')
    model = read(meta/'project-model.json')['buildUnits']
    require(data['build_model'] == dict(kind='MAVEN', evidence=cfg['build_descriptor']) and
            classpath['buildDescriptor'] == relative(cfg['build_descriptor']) and len(model) == 1 and
            model[0]['id'] == unit and model[0]['buildSystem'] == 'MAVEN' and model[0]['path'] == '.' and
            model[0]['languageLevel'] == classpath['languageLevel'] == data['build_unit']['language_level'],
            'RAW_MAVEN_SELECTION')
    expected = [dict(id=value, path=path, role='PRODUCTION', inclusion='INCLUDED', origin='DECLARED_BUILD')
                for path, value in roots.items()]
    require(sorted(model[0]['sourceRoots'], key=lambda row: java_key(row['path'])) == expected,
            'RAW_MAVEN_SOURCE_ROOTS')
    direct = cfg['direct_maven']
    verify_maven(out, direct)
    require(authority['environment']['direct_maven'] ==
            {re.sub(r'(?<!^)(?=[A-Z])', '_', k).lower(): v for k, v in direct.items()}, 'RAW_MAVEN_AUTHORITY')
    # Jackson serializes these four Java Paths as file URIs.
    recorded = dict(classpath['directMaven'])
    for name in ('executable', 'distributionArchive', 'userSettings', 'globalSettings'):
        uri = urlsplit(recorded[name])
        require(uri.scheme == 'file' and not (uri.netloc or uri.query or uri.fragment), 'RAW_MAVEN_URI')
        recorded[name] = unquote(uri.path)
    require(recorded == direct and direct['distributionSha256'] == classpath['distributionSha256'] and
            classpath['mavenVersion'] == maven_posix.VERSION and
            posixpath.basename(unquote(urlsplit(classpath['distributionUrl']).path)) == maven_posix.ARCHIVE,
            'RAW_MAVEN_EXECUTION')
    environment = model[0]['environment']
    cp, resolved = classpath['compileClasspath'], classpath['resolutionArtifacts']
    artifacts = ('repositoryOrigin', 'repositoryRelativePath', 'byteLength', 'sha256')
    require([r['classpathOrdinal'] for r in cp] == list(range(len(cp))) and
            environment['classpath'] == [r['absolutePath'] for r in cp] and
            environment['compilerOptions']['maven.compiler.release'] == str(classpath['languageLevel']) and
            environment['jdkDescriptor'] == classpath['javaVendor'] + ':' + classpath['javaRuntimeVersion'] and
            classpath['classpathManifestHash'] == manifest_hash('m2m-real-project-maven-classpath-v1', cp,
                ('classpathOrdinal', 'coordinate', 'scope', *artifacts)) and
            classpath['resolutionArtifactManifestHash'] == manifest_hash(
                'm2m-real-project-maven-resolution-artifacts-v1', resolved, ('coordinate', 'usage', *artifacts)),
            'RAW_MAVEN_CLASSPATH')
    fields = dict(coordinates=classpath['projectCoordinates'], languageLevel=str(classpath['languageLevel']),
                  mavenVersion=classpath['mavenVersion'], javaRuntimeVersion=classpath['javaRuntimeVersion'],
                  javaVendor=classpath['javaVendor'], effectivePom=classpath['effectivePomSha256'],
                  dependencyTree=classpath['dependencyTreeSha256'],
                  resolutionArtifacts=classpath['resolutionArtifactManifestHash'])
    body = '|'.join(segment(k, v) for k,v in fields.items())
    require(classpath['mavenModelHash'] == framed_hash('m2m-real-project-maven-model-v1', body), 'RAW_MAVEN_MODEL')
    pom, tree = meta/'effective-pom.xml', meta/'dependency-tree.txt'
    require(sha(pom.read_bytes()) == classpath['effectivePomSha256'] and
            sha(tree.read_bytes()) == classpath['dependencyTreeSha256'] and
            data['dependency_discovery'] == dict(effective_pom_file=str(pom), dependency_tree_file=str(tree),
                classpath_manifest_file=str(meta/'compile-classpath.json'),
                compile_classpath_artifact_count=len(classpath['compileClasspath']),
                resolution_pom_and_jar_count=len(classpath['resolutionArtifacts']),
                classpath_semantic_hash=classpath['classpathManifestHash'], maven_model_hash=classpath['mavenModelHash'],
                resolution_artifact_manifest_hash=classpath['resolutionArtifactManifestHash']), 'RAW_MAVEN_EVIDENCE')


def verify_scope(out, cfg, authority):
    """Reconcile the approved effective scope before parsing and again from retained metadata."""
    meta = out/'intake'
    project = authority['project_intake']
    scope = rules(cfg)
    included = [dict(path=row['pathPrefix'], role=row['role'], reason=row['reason'])
                for row in scope['rules'] if row['inclusion'] == 'INCLUDED']
    require(read(out/'scope.json') == scope and
            project['source_scope'] == dict(version=scope['version'], checksum=scope['checksum']) and
            project['source_roots'] == dict(included=included, excluded=cfg['exclusions']), 'RAW_EFFECTIVE_SCOPE')
    snapshot = read(meta/'subject-content-manifest.json')
    unit, roots, expected, decisions = inventory(cfg, snapshot)
    entries = expected['entries']
    require(authority['subject_repository']['content_manifest'] ==
            dict(file=str(meta/'subject-content-manifest.json'), semantic_hash=snapshot['contentManifestHash'],
                 snapshot_id=snapshot['snapshotId']) and
            project['source_inventory'] == dict(file=str(meta/'source-inventory.json'),
                semantic_hash=expected['manifestHash'], included_file_count=len(entries)) and
            read(meta/'source-inventory.json') == expected, 'RAW_EFFECTIVE_INVENTORY')
    ledger = read(meta/'java-path-scope-ledger.json')
    rows = ledger['entries']
    body = '\n'.join('\t'.join((r['path'], r['terminal'], r['authorityBasis'])) for r in rows)
    counts = Counter(r['terminal'] for r in rows)
    terminals = {name for name, _ in EXCLUDED} | {
        'ADMITTED_PRODUCTION', 'UNSUPPORTED_SOURCE_ROLE', 'RESOLUTION_ONLY', 'SCOPE_UNRESOLVED'}
    require(rows == decisions and terminals == ledger['terminalCounts'].keys() and
            all(type(n) is int and n == counts[k] for k,n in ledger['terminalCounts'].items()) and
            ledger['contractVersion'] == 'java-path-scope-v1' and ledger['conserved'] is True and
            ledger['ledgerSha256'] == framed_hash('java-path-scope-v1', body) and
            ledger['discoveredJavaPaths'] == len(rows), 'RAW_JAVA_SCOPE_LEDGER')
    verify_build(out, cfg, authority, unit, roots)
    return unit, roots, entries


INTAKE_MEMBERS = ('source-inventory.json', 'subject-content-manifest.json', 'compile-classpath.json',
                  'effective-pom.xml', 'dependency-tree.txt', 'environment.json')
RETAINED = (*maven_posix.RETAINED, 'PREPARATION_FREEZE.json', 'intake-config.json', 'authority.yaml',
            'scope.json', 'ADAPTER_PIN.json', 'intake/project-model.json', 'intake/java-path-scope-ledger.json',
            *('intake/' + name for name in INTAKE_MEMBERS))


def retained_members(cfg):
    # verify_maven authenticates the content-addressed launcher name.
    return (*RETAINED, Path(cfg['direct_maven']['executable']).name)


def bind_source_index(index, declared, selection, *, assign):
    """Join normalized files to the inventory's actual winning root, before sealing and on replay."""
    unit, roots, entries = selection
    require(len(declared) == len(roots) and {r['path']: r['id'] for r in declared} == roots and
            all(r['build_unit_id'] == unit and r['source_set_role'] == 'PRODUCTION' and
                r['origin'] == 'DECLARED_BUILD' and r['inclusion_state'] == 'INCLUDED'
                for r in declared), 'RAW_SOURCE_ROOT_IDENTITY')
    files = {r['path']: (r['sourceId'], roots[r['sourceRootPath']], r['byteLength'], r['contentSha256'],
                         r['encoding']) for r in entries}
    require(len(entries) == len(index['files']) and
            {r['path']: (r['native_id'], r['source_root_id'], r['bytes'], r['sha256'], r['encoding'])
             for r in index['files']} == files, 'RAW_SOURCE_FILE_IDENTITY')
    for row in index['types']:
        source = files[row['path']]
        require(row['source_root_id'] == source[1] and row['source_sha256'] == source[3],
                'RAW_TYPE_SOURCE_IDENTITY')
    for rows in (index['files'], index['types']):
        for row in rows:
            require(row['build_unit_id'] == unit or (assign and row['build_unit_id'] is None),
                    'RAW_SOURCE_BUILD_UNIT_CONFLICT')
            if assign:
                row['build_unit_id'] = unit
    return files


def verify_projection(out, cfg, canonical, root):
    """Join the inventory, validated package and adapter output by native identity."""
    authority = read(out/'authority.yaml')
    unit, roots, entries = verify_scope(out, cfg, authority)
    for name in INTAKE_MEMBERS:
        original = sha((out/'intake'/name).read_bytes())
        for copy in (out/'native-analysis/intake', root/'native-support/intake'):
            require(sha((copy/name).read_bytes()) == original, 'RAW_PACKAGE_INTAKE_CHANGED:' + name)
    index = read(root/'native/source-index.json')
    coverage = read(root/'coverage.json')['sources']
    snapshot = authority['subject_repository']['content_manifest']['snapshot_id']
    require(canonical['analysis']['scope_manifest_hash'] == authority['project_intake']['source_scope']['checksum']
            and [(r['id'], r['repository_key'], r['revision']) for r in canonical['repository_snapshots']] ==
                [(snapshot, cfg['repository_key'], cfg['commit'])]
            and [(r['id'], r['repository_snapshot_id'], r['build_system']) for r in canonical['build_units']] ==
                [(unit, snapshot, 'MAVEN')] and
            coverage['source_roots'] == canonical['source_roots'], 'RAW_SOURCE_ROOT_IDENTITY')
    files = bind_source_index(index, canonical['source_roots'], (unit, roots, entries), assign=False)
    require(len(entries) == len(canonical['source_files']) == coverage['files'] and
            all(r['source_set_role'] == 'PRODUCTION' and r['inclusion_state'] == 'INCLUDED'
                for r in canonical['source_files']) and
            {r['path']: (r['id'], r['source_root_id'], r['original_byte_length'], r['original_hash'], r['encoding'])
             for r in canonical['source_files']} == files, 'RAW_SOURCE_FILE_IDENTITY')
