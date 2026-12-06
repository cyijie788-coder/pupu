"""Build pupu with the signed 4.4.1 arm64 distribution as the dependency cache."""
from pathlib import Path
import argparse
import datetime
import hashlib
import importlib.util
import json
import marshal
import os
import plistlib
import shutil
import struct
import subprocess
import sys
import tempfile

import PyInstaller
from PyInstaller.archive.readers import CArchiveReader
from PyInstaller.archive.writers import CArchiveWriter, ZlibArchiveWriter
from PyInstaller.utils import osx

ROOT = Path(__file__).resolve().parents[1]
APP = ROOT / 'app'
sys.path[:0] = [str(APP), str(APP / 'packaging')]
from src.edition import EXPERIENCE, EXPERIENCE_META
from profile_gate import product_source_manifest_from_git, write_product_source


def run(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def git(*args):
    return run('git', '-C', ROOT, *args)


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(',', ':')) + '\n')


def module_archive(reader, target):
    """Compile included first-party modules and retain upstream third-party wheels verbatim."""
    payload = reader.extract('PYZ.pyz')
    archive = reader.open_embedded_archive('PYZ.pyz')
    if payload[4:8] != importlib.util.MAGIC_NUMBER:
        raise ValueError('Build with the Python minor version used by the dependency cache')
    entries = []
    with target.open('wb') as stream:
        stream.write(bytes(ZlibArchiveWriter._HEADER_LENGTH))
        for name, (kind, offset, length) in archive.toc.items():
            module = Path(*name.split('.'))
            filename = module / '__init__.py' if kind == 1 else module.with_suffix('.py')
            if (name == 'src' or name.startswith('src.')) and kind in {0, 1}:
                source = APP / filename
                code = compile(source.read_bytes(), str(filename), 'exec', optimize=0)
                entries.append(ZlibArchiveWriter._write_entry(stream, (name, str(filename), 'PYMODULE'), {name: code}))
            else:
                entries.append((name, (kind, stream.tell(), length)))
                stream.write(payload[offset:offset + length])
        table = stream.tell()
        stream.write(marshal.dumps(entries))
        stream.seek(0)
        stream.write(b'PYZ\x00' + importlib.util.MAGIC_NUMBER + struct.pack('!i', table))


def executable(original, destination, modules, temp):
    reader = CArchiveReader(str(original))
    entries = [(option, '', False, 'o') for option in reader.options]
    for name, (_, _, _, compressed, kind) in reader.toc.items():
        if kind == 'z':
            filename = modules
        elif kind in {'m', 's'}:
            filename = temp / (name + '.pyc')
            source_entry = APP / (name + '.py')
            if kind == 's' and source_entry.is_file():
                filename = source_entry
            else:
                filename.write_bytes(importlib.util.MAGIC_NUMBER + bytes(12) + reader.extract(name))
        else:
            raise ValueError(f'Unexpected bootstrap member {name}')
        entries.append((name, str(filename), compressed, kind))
    pkg = temp / (destination.name + '.pkg')
    CArchiveWriter(str(pkg), entries, 'libpython3.11.dylib')
    loader = 'run' if original.name == 'lulu-agent-cli' else 'runw'
    shutil.copyfile(Path(PyInstaller.__file__).parent / 'bootloader/Darwin-64bit' / loader, destination)
    os.chmod(destination, 0o755)
    osx.binary_to_target_arch(str(destination), 'arm64')
    osx.remove_signature_from_binary(str(destination))
    with destination.open('ab') as out, pkg.open('rb') as src:
        shutil.copyfileobj(src, out)
    osx.fix_exe_for_code_signing(str(destination))
    osx.sign_binary(str(destination), None)


def build(base, output):
    if output.name != 'pupu.app' or output.exists():
        raise ValueError('Choose an unused build destination ending in pupu.app')
    if git('status', '--porcelain', '--untracked-files=no'):
        raise ValueError('Commit the reviewed product sources before packaging')
    run('codesign', '--verify', '--deep', '--strict', base)
    origin = git('rev-parse', 'v4.4.1^{commit}')
    original_profile = json.loads((base / 'Contents/Resources/build_profile.json').read_text())
    if original_profile['source_commit'] != origin or original_profile['version'] != '4.4.1':
        raise ValueError('Dependency cache must match the published v4.4.1 source')
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=output.parent) as work:
        temp = Path(work)
        bundle = temp / output.name
        run('cp', '-cR', base, bundle)
        resources = bundle / 'Contents/Resources'
        executables = bundle / 'Contents/MacOS'
        modules = temp / 'modules.pyz'
        module_archive(CArchiveReader(str(base / 'Contents/MacOS/Lulu')), modules)
        for name in ('Lulu', 'lulu-agent-cli', 'lulu-agent-core'):
            executable(base / 'Contents/MacOS' / name, executables / name, modules, temp)
        for changed in git('diff', '--name-only', 'v4.4.1', 'HEAD', '--', 'app/src/ui').splitlines():
            relative = Path(changed).relative_to('app')
            dest = resources / relative
            if dest.is_file() and dest.suffix != '.py':
                shutil.copyfile(ROOT / changed, dest)
        shutil.copyfile(ROOT / 'branding/AppIcon.icns', resources / 'AppIcon.icns')
        for name in ('LICENSE', 'THIRD_PARTY_NOTICES.md'):
            shutil.copyfile(ROOT / name, resources / name)
        upstream = resources / 'AUTHORSHIP.json'
        shutil.copyfile(upstream, resources / 'UPSTREAM_AUTHORSHIP.json')
        head, tree = git('rev-parse', 'HEAD'), git('rev-parse', 'HEAD^{tree}')
        source = product_source_manifest_from_git('external_candidate', head, tree, root=APP)
        digest = write_product_source(resources / 'product_source.json', source)
        profile = {**original_profile, **EXPERIENCE_META, 'edition': EXPERIENCE, 'source_commit': head,
                   'source_tree': tree, 'product_source_sha256': digest}
        write_json(resources / 'build_profile.json', profile)
        authors = json.loads(upstream.read_text())
        authors.update(project='pupu', upstream_project='Lulu', customization_credit='个人定制：陈奕洁', source_commit=head, source_tree=tree,
                       build_git_commit=head[:7], product_source_sha256=digest,
                       build_time_utc=datetime.datetime.now(datetime.timezone.utc).isoformat(),
                       build_profile_sha256=hashlib.sha256((resources/'build_profile.json').read_bytes()).hexdigest())
        write_json(upstream, authors)
        skill_manifest = resources / 'skills/lulu-agent/manifest.json'
        skill = json.loads(skill_manifest.read_text())
        skill['product_identity']['source_revision'] = head
        write_json(skill_manifest, skill)
        descriptor = resources / 'standalone-install.v1.json'
        write_json(descriptor, {**json.loads(descriptor.read_text()), 'source_revision': head})
        info = bundle / 'Contents/Info.plist'
        values = plistlib.loads(info.read_bytes())
        for key in ('CFBundleName', 'CFBundleDisplayName', 'NSAudioCaptureUsageDescription',
                    'NSMicrophoneUsageDescription', 'NSScreenCaptureUsageDescription'):
            values[key] = values[key].replace('Lulu', 'pupu')
        values.update(CFBundleIdentifier=EXPERIENCE_META['bundle_id'],
                      CFBundleGetInfoString='pupu · 个人定制：陈奕洁 · 基于 Lulu 4.4.1 · 原作者 兆基',
                      LuluBuildIdentity='experience', LuluUploadTarget='none')
        info.write_bytes(plistlib.dumps(values))
        run('codesign', '--force', '--sign', '-', '--timestamp=none', bundle)
        run('codesign', '--verify', '--deep', '--strict', bundle)
        from src.core.agent_entry.standalone_source import inspect_install_source
        inspect_install_source(bundle)
        bundle.rename(output)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--base', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    options = parser.parse_args()
    build(options.base.resolve(), options.output.expanduser().resolve())
