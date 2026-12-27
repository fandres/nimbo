"""Native macOS icon and DMG helpers (Apple tools run only on macOS)."""
from pathlib import Path
import os
import subprocess


def run(*args,**kwargs):subprocess.run([str(a) for a in args],check=True,**kwargs)


def app_icon(root,work):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage,QPainter
    from PySide6.QtSvg import QSvgRenderer
    icons=work/'nimbo.iconset';icons.mkdir()
    renderer=QSvgRenderer(str(root/'packaging/nimbo.svg'))
    for size in (16,32,128,256,512):
        for scale in (1,2):
            pixels=size*scale
            image=QImage(pixels,pixels,QImage.Format_ARGB32);image.fill(Qt.transparent)
            painter=QPainter(image);renderer.render(painter);painter.end()
            suffix='@2x' if scale==2 else ''
            if not image.save(str(icons/f'icon_{size}x{size}{suffix}.png')):raise RuntimeError('Cannot render macOS icon')
    destination=work/'nimbo.icns'
    run('iconutil','-c','icns',icons,'-o',destination)
    return destination


def create_dmg(bundle,artifact,work,version,environment):
    (bundle/'Applications').symlink_to('/Applications',target_is_directory=True)
    run('codesign','--verify','--deep','--strict',bundle/'Nimbo.app')
    run('hdiutil','create','-volname',f'Nimbo {version}','-srcfolder',bundle,'-format','UDZO',artifact)
    run('hdiutil','verify',artifact)
    mount=work/'mounted';mount.mkdir()
    run('hdiutil','attach','-readonly','-nobrowse','-mountpoint',mount,artifact)
    try:run(mount/'Nimbo.app/Contents/MacOS/Nimbo','--smoke-test',env=environment,timeout=60)
    finally:run('hdiutil','detach',mount)
