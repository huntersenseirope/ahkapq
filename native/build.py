# 📡 free trading signals — daily picks: https://194-242-56-10.sslip.io/m/gh
"""Build the local macOS wrapper; never installs or includes private data."""
import argparse
import pathlib
import plistlib
import shutil
import subprocess

parser = argparse.ArgumentParser()
parser.add_argument('--data-dir', help='Optional existing data directory for a personal upgrade')
args = parser.parse_args()
root = pathlib.Path(__file__).resolve().parents[1]
output = root / '.build'
app = output / 'SignalDesk.app'
contents = app / 'Contents'
binary = contents / 'MacOS'
resources = contents / 'Resources'
backend = resources / 'backend'
binary.mkdir(parents=True, exist_ok=True)
backend.mkdir(parents=True, exist_ok=True)
shutil.copy2(root / 'native/SignalDesk.icns', resources / 'SignalDesk.icns')
for name in ['server.py', 'paper_engine.py', 'providers.py', 'demo.py', 'research_data.py', 'quant.py']:
    shutil.copy2(root / name, backend / name)
shutil.copytree(root / 'dist', backend / 'dist', dirs_exist_ok=True)
info = {'CFBundleExecutable':'ResearchDesk', 'CFBundleIdentifier':'local.personal.stock-research-desk',
        'CFBundleName':'SignalDesk', 'CFBundleDisplayName':'SignalDesk', 'CFBundleIconFile':'SignalDesk.icns',
        'CFBundlePackageType':'APPL', 'CFBundleShortVersionString':'0.12', 'CFBundleVersion':'12',
        'LSMinimumSystemVersion':'12.0', 'NSHighResolutionCapable':True, 'NSPrincipalClass':'NSApplication',
        'NSAppTransportSecurity':{'NSAllowsLocalNetworking':True}}
if args.data_dir:
    info['ResearchDataDirectory'] = str(pathlib.Path(args.data_dir).expanduser().resolve())
with (contents / 'Info.plist').open('wb') as target:
    plistlib.dump(info, target)
subprocess.run(['/usr/bin/swiftc','-O','-module-cache-path',str(output / 'swift-module-cache'),
                '-framework','Cocoa','-framework','WebKit',str(root / 'native/ResearchDesk.swift'),
                '-o',str(binary / 'ResearchDesk')], check=True)
subprocess.run(['/usr/bin/codesign','--force','--sign','-',str(app)], check=True)
print(app)
