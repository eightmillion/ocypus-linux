#!/usr/bin/env python3
"""Install a native Linux wrapper around a locally supplied Ocypus Display 1.0.76."""
import argparse
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

VERSION = '1.0.76'
ELECTRON = '45.8.2'
HERE = Path(__file__).resolve().parent

def run(*args):
    print('+', ' '.join(map(str,args)), flush=True)
    subprocess.run(list(map(str,args)), check=True)

def need(tool):
    result = shutil.which(tool)
    if not result:
        raise RuntimeError(f'{tool} not found; see README.md for dependencies')
    return result

def exact(s, old, new, where):
    if s.count(old) != 1:
        raise RuntimeError(f'{where}: expected exactly one occurrence of {old[:100]!r}; unsupported or already patched build')
    return s.replace(old, new, 1)

def apply_file(app, rel, pairs):
    p=app/rel
    s=p.read_text()
    for old,new in pairs:
        s=exact(s,old,new,rel)
    p.write_text(s)

def copy_missing(src,dst):
    if not src.is_dir():
        return
    for p in src.rglob('*'):
        rel=p.relative_to(src)
        if p.is_dir():
            (dst/rel).mkdir(parents=True,exist_ok=True)
        elif not (dst/rel).exists():
            (dst/rel).parent.mkdir(parents=True,exist_ok=True)
            shutil.copy2(p,dst/rel)
        elif p.name=='region.json':
            # External resources may contain authoritative model metadata.
            try:
                old=json.loads((dst/rel).read_text())
                ext=json.loads(p.read_text())
                old.update(ext)
                (dst/rel).write_text(json.dumps(old,indent=2,ensure_ascii=False))
            except (ValueError, OSError, TypeError):
                pass

def locate_archive(source,work):
    if source.is_dir():
        for candidate in (source/'app.asar', source/'resources/app.asar'):
            if candidate.is_file(): return candidate
        raise RuntimeError('Directory must contain app.asar or resources/app.asar (or be an extracted application).')
    if source.suffix.lower()=='.asar': return source
    if source.suffix.lower() not in ('.exe','.7z','.zip'):
        raise RuntimeError('Supply the original official installer EXE, app.asar, or its resources directory.')
    seven=next((shutil.which(x) for x in ('7zz','7z','7za') if shutil.which(x)),None)
    if not seven: raise RuntimeError('Install 7-Zip (7z/7zz) to extract the Windows installer.')
    install=work/'installer'
    install.mkdir()
    run(seven,'x','-y',f'-o{install}',source)
    found=list(install.rglob('app.asar'))
    if len(found)==1: return found[0]
    # Electron-builder NSIS installers often store the x64 application in app-64.7z.
    nested=[p for p in install.rglob('*.7z') if p.name.lower() in ('app-64.7z','app-x64.7z')]
    if len(nested)==1:
        payload=work/'payload'
        payload.mkdir()
        run(seven,'x','-y',f'-o{payload}',nested[0])
        found=list(payload.rglob('app.asar'))
        if len(found)==1: return found[0]
    raise RuntimeError('Could not locate a unique x64 app.asar in the installer. Supply the official installed resources directory instead.')

def extract(source,app,work):
    if source.is_dir() and (source/'package.json').is_file() and (source/'main/launcher.js').is_file():
        shutil.copytree(source,app,dirs_exist_ok=True)
        return
    asar=locate_archive(source,work)
    run(need('npx'),'--yes','@electron/asar@3.4.1','extract',asar,app)
    # The ASAR extractor copies unpacked entries from the adjacent app.asar.unpacked directory.
    copy_missing(asar.parent/'main',app/'main')

FONT_PATCH=r"""if (process.platform === 'linux') {
        try {
          const stdout = await new Promise((resolve, reject) => {
            require('child_process').execFile(
              '/usr/bin/fc-list', ['--format=%{family[0]}|'],
              {timeout: 5000, maxBuffer: 4 * 1024 * 1024},
              (err, stdout) => err ? reject(err) : resolve(stdout)
            );
          });
          const fonts = [...new Map(stdout.split('|')
            .map(s => s.trim().normalize('NFC')).filter(Boolean)
            .map(s => [s.toLowerCase(), s])).values()];
          return fonts.length ? fonts.sort((a,b)=>a.localeCompare(b)) : ['sans-serif','serif','monospace'];
        } catch (err) {
          log.error('Linux font enumeration failed:', err);
          return ['sans-serif','serif','monospace'];
        }
      }
      return await fontList.getFonts();"""

PATH_PATCH="""function isPath(_0x680735){
if(process.platform==='linux'){
try{
const f=fs.realpathSync(_0x680735);
return [path.join(appPath,'main','media'),path.join(appPath,'main','_replace_'+name,'media')].some(r=>fs.existsSync(r)&&f.startsWith(fs.realpathSync(r)+path.sep));
}catch{return false;}
}
"""

def patch(app):
    pkg=json.loads((app/'package.json').read_text())
    if pkg.get('name')!='Ocypus_Display' or pkg.get('version')!=VERSION:
        raise RuntimeError(f"Unsupported package: {pkg.get('name')} {pkg.get('version')}; installer supports Ocypus Display {VERSION} only.")
    if not (app/'ui/Ocypus_Display/dist/index.html').is_file():
        raise RuntimeError('Bundled frontend is missing.')
    if not list((app/'main').rglob('themePreLoad/themes/*.ht')):
        raise RuntimeError('Theme archives missing. Provide the complete vendor resources directory, not just app.asar.')
    apply_file(app,'main/bootstrap.js',[
        ('await publicFun.checkAdmin();','if (process.platform === "win32") await publicFun.checkAdmin();'),
        ('if (openAtLogin) {','if (openAtLogin && process.platform === "win32") {'),
        ('    i18n.createTray(','    if (process.platform === "win32") i18n.createTray('),
        ('(cfg.autoUpdate || cfg.autoUpdate === undefined) &&','process.platform === "win32" && (cfg.autoUpdate || cfg.autoUpdate === undefined) &&'),
        ('    if (same) {\n      return;\n    }',''),
        ('fs.copySync(mediaList, targetPath, {','if (!same) fs.copySync(mediaList, targetPath, {'),
        ('    SystemClass.open();','    if (process.platform === "win32") SystemClass.open();'),
    ])
    apply_file(app,'main/util/public.js',[
        ("if(app['isPackaged']){const _0x251e24=app['getName']()", "if(app['isPackaged']||process.platform==='linux'){const _0x251e24=process.env.appName||app['getName']()"),
        ("function isPath(_0x680735){",PATH_PATCH),
        ("return!app['isPackaged']&&_0x1a8fd3['webContents']['openDevTools']","return process.env.OCYPUS_DEVTOOLS==='1'&&!app['isPackaged']&&_0x1a8fd3['webContents']['openDevTools']"),
        ("async function installService(_0x1d0701,_0x1bf931=!![]){","async function installService(_0x1d0701,_0x1bf931=!![]){if(process.platform==='linux')return false;"),
        ("async function checkForUpdate(_0x67c006=![]){","async function checkForUpdate(_0x67c006=![]){if(process.platform==='linux')return false;"),
    ])
    # Reject media paths outside media directories even for HLS source files,
    # which the vendor serves before its normal static-file path check.
    apply_file(app,'main/util/port.js',[
        ("if(!_0x33e6ed){","if(!_0x33e6ed||!publicFun['isPath'](_0x33e6ed)){"),
        ("if(!_0x2129ec){","if(!_0x2129ec||!publicFun['isPath'](_0x2129ec)){"),
    ])
    apply_file(app,'main/util/system.js',[
        ('async function getText(){',"async function getText(){if(process.platform==='linux')return require('./linux-telemetry').read();"),
        ("static async['openInternal'](_0x5604cc,_0x342d19,_0x40db56){","static async['openInternal'](_0x5604cc,_0x342d19,_0x40db56){if(process.platform==='linux')return;"),
    ])
    shutil.copy2(HERE/'linux-telemetry.js',app/'main/util/linux-telemetry.js')
    apply_file(app,'main/routes/home.js',[('return await fontList.getFonts();',FONT_PATCH)])
    apply_file(app,'main/_baseClass/device.js',[
        ("vidWhiteList?.['includes'](_0x2c9cc7)","vidWhiteList?.['includes'](String(_0x2c9cc7).toUpperCase())"),
        ("_0x5e659c?.['includes'](_0x1b5b18)","_0x5e659c?.['includes'](String(_0x1b5b18).toUpperCase())"),
    ])
    apply_file(app,'main/util/deviceList.js',[
        ("_0x195a4f['label']=friendlyName","_0x195a4f['label']=friendlyName||(String(_0x41446a).toUpperCase()==='33C3'?'Ocypus Display':_0x2e1d66||'')"),
    ])
    # Windows-specific USB recovery is not appropriate on Linux.
    p=app/'main/constant/index.js'
    s=p.read_text()
    s=exact(s,'function getEffectiveKillMode(saved) {','function getEffectiveKillMode(saved) {\n  if (process.platform === "linux") return false;','main/constant/index.js')
    p.write_text(s)
    for rel in ('main/index.js','main/bootstrap.js'):
        p=app/rel
        s,count=re.subn(r'if\s*\(!app\.isPackaged\)\s*\{(?=\s*mainWindow\.webContents\.openDevTools\s*\()',
            "if (!app.isPackaged && process.env.OCYPUS_DEVTOOLS === '1') {",p.read_text())
        if count != (9 if rel=='main/index.js' else 2): raise RuntimeError(f'{rel}: unexpected DevTools pattern count {count}')
        p.write_text(s)
    # Populate missing region metadata from the vendor's local product image names.
    brand=app/'main/_replace_Ocypus_Display'
    region=brand/'region.json'
    if not region.is_file(): region=app/'main/region.json'
    data=json.loads(region.read_text())
    roots=[app/'main/media/upload/image',brand/'media/upload/image']
    for root in roots:
        for image in root.glob('*.jpg'):
            if not re.fullmatch(r'[A-Za-z0-9_-]+',image.stem) or image.stem.lower()=='banner': continue
            item=data.setdefault(image.stem,{})
            if not isinstance(item,dict): continue
            label=item.get('label') or f'Ocypus Display ({image.stem})'
            for k,v in [('label',label),('describe',label),('url',image.name),('value',image.stem)]:
                if not item.get(k):item[k]=v
    region.write_text(json.dumps(data,indent=2,ensure_ascii=False))
    # Ensure even unknown region codes have a visible description, without altering firmware fields.
    apply_file(app,'main/_baseClass/device.js',[
        ("'label':_0x4b6d2e||this['regionObj']?.[data?.['region']]?.['label'],","'label':_0x4b6d2e||this['regionObj']?.[data?.['region']]?.['label']||'Ocypus Display','describe':this['regionObj']?.[data?.['region']]?.['describe']||_0x4b6d2e||data?.['model']||'Ocypus Display',"),
    ])
    (app/'main/themes').mkdir(exist_ok=True)
    (app/'hasLaunched.txt').unlink(missing_ok=True)
    for rel in ['main/index.js','main/bootstrap.js','main/util/public.js','main/util/port.js','main/util/system.js','main/routes/home.js','main/_baseClass/device.js','main/util/deviceList.js','main/constant/index.js','main/util/linux-telemetry.js']:
        subprocess.run([need('node'),'--check',str(app/rel)],check=True)
    print('All version-checked patches passed JavaScript syntax checks.',flush=True)

def install_ffmpeg(app):
    # The Windows bundle lacks Linux installer binaries. Use distro FFmpeg directly.
    for tool in ('ffmpeg','ffprobe'):
        exe=need(tool)
        root=app/'node_modules'/f'@{tool}-installer'/tool
        pkg=json.loads((root/'package.json').read_text())
        module=root/(pkg.get('main') or 'index.js')
        # Verify the package entrypoint is contained in this directory.
        if not module.resolve().is_relative_to(root.resolve()):
            raise RuntimeError(f'Unexpected {tool} package entrypoint')
        if not module.is_file(): raise RuntimeError(f'Missing {tool} installer module: {module}')
        output=subprocess.check_output([exe,'-version'],text=True).splitlines()[0]
        version=output.split()[2] if len(output.split())>2 else 'system'
        module.write_text('module.exports = '+json.dumps({'path':exe,'version':version})+';\n')
        print(f'{tool}: using {exe}',flush=True)

def runtime(dest,work,existing):
    if existing:
        binary=existing.resolve()
        if not binary.is_file() or not (binary.parent/'resources/default_app.asar').is_file():
            raise RuntimeError('--electron must point to a complete Linux Electron distribution executable')
        v=subprocess.check_output([str(binary),'--version'],text=True).strip()
        if v!='v'+ELECTRON: raise RuntimeError(f'Expected Electron v{ELECTRON}, got {v}')
        shutil.copytree(binary.parent,dest,dirs_exist_ok=True)
    else:
        prefix=work/'electron-npm'
        run(need('npm'),'install','--prefix',prefix,'--no-audit','--no-fund','--no-save',f'electron@{ELECTRON}')
        shutil.copytree(prefix/'node_modules/electron/dist',dest,dirs_exist_ok=True)

LAUNCH='''#!/usr/bin/env bash
set -euo pipefail
base=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
cd "$base/app"
export appName=Ocypus_Display
exec "$base/runtime/electron" "$base/app" "$@"
'''

DESKTOP='''#!/usr/bin/env python3
from pathlib import Path
import os
base=Path(__file__).resolve().parent
directory=Path(os.environ.get('XDG_DATA_HOME') or Path.home()/'.local/share')/'applications'
directory.mkdir(parents=True,exist_ok=True)
def quote(s):
    s=str(s).replace('\\\\','\\\\\\\\').replace('"','\\\\"').replace('$','\\\\$').replace('`','\\\\`').replace('%','%%')
    return '"'+s.replace('\\\\','\\\\\\\\')+'"'
icon=base/'app/main/media/upload/image/logo_light.png'
p=directory/'ocypus-display-linux.desktop'
p.write_text('[Desktop Entry]\\nType=Application\\nName=Ocypus Display (Linux)\\nComment=Native LCD controller\\nExec='+quote(base/'launch.sh')+'\\nIcon='+(str(icon) if icon.is_file() else 'utilities-system-monitor')+'\\nTerminal=false\\nCategories=Utility;System;\\n')
print('Desktop launcher:',p)
'''

def main():
    ap=argparse.ArgumentParser(description=__doc__)
    ap.add_argument('source',type=Path,help='Official Windows setup EXE, app.asar, resources directory, or fresh extracted application')
    ap.add_argument('--destination',type=Path,default=Path.home()/'ocypus-linux')
    ap.add_argument('--electron',type=Path,help='Reuse a tested native Electron 45.8.2 executable instead of downloading it')
    ap.add_argument('--no-desktop',action='store_true')
    ap.add_argument('--archive',action='store_true',help='Create a private local tar.gz backup of the installed application')
    args=ap.parse_args()
    if os.geteuid()==0:raise RuntimeError('Run as a regular desktop user, not root.')
    if sys.platform!='linux' or platform.machine() not in ('x86_64','AMD64'):
        raise RuntimeError('This installer is tested against Linux x86_64; ARM and other architectures are not supported.')
    src=args.source.expanduser().resolve()
    dst=args.destination.expanduser().resolve()
    if not src.exists():raise RuntimeError(f'Source not found: {src}')
    if dst.exists():raise RuntimeError(f'Destination already exists: {dst}; choose a different --destination. No existing installation was changed.')
    if src.is_dir() and dst.is_relative_to(src):raise RuntimeError('Destination must not be inside the source.')
    for t in ('node','ffmpeg','ffprobe','fc-list'):need(t)
    dst.parent.mkdir(parents=True,exist_ok=True)
    archive=dst.parent/f'{dst.name}-{VERSION}-linux-x64.tar.gz'
    if args.archive and archive.exists():raise RuntimeError(f'Archive already exists: {archive}')
    with tempfile.TemporaryDirectory(prefix='.ocypus-install-',dir=dst.parent) as tmp:
        work=Path(tmp)
        stage=work/'package'
        stage.mkdir()
        app=stage/'app'
        extract(src,app,work)
        patch(app)
        install_ffmpeg(app)
        runtime(stage/'runtime',work,args.electron)
        for fn,contents in [('launch.sh',LAUNCH),('install-desktop.py',DESKTOP)]:
            p=stage/fn
            p.write_text(contents)
            p.chmod(0o755)
        shutil.copy2(HERE/'README.md',stage/'README.md')
        shutil.move(stage,dst)
    if not args.no_desktop: run(sys.executable,dst/'install-desktop.py')
    if args.archive:
        print('Creating private portable archive...',flush=True)
        with tarfile.open(archive,'w:gz') as tf:tf.add(dst,arcname=dst.name)
        print('Archive:',archive)
    print(f'Installed. Launch with: {dst}/launch.sh')
    print('If the LCD is inaccessible, verify serial permissions; see README.md.')

if __name__=='__main__':
    try:main()
    except (RuntimeError, OSError, ValueError, subprocess.CalledProcessError) as e:
        print(f'Installation failed: {e}',file=sys.stderr)
        sys.exit(1)
