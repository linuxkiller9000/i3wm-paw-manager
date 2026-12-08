# Maintainer: dark flare
# The sum below is GitHub's archive of the v0.4.0 tag, taken from the tarball
# makepkg downloaded on 2026-12-08. The v0.4.0 tag itself carries SKIP on
# purpose: GitHub builds the archive from the tag, so the tagged commit cannot
# carry its own tarball's sum, and this commit on main is where the real sum
# lands. Build from main, not from the tag, if the sum matters. GitHub generates these archives on request and
# does not promise they stay byte-identical, so a sum that stops matching is not
# automatically a changed release: check the tarball against the tag, then update
# the sum with `makepkg -g >> PKGBUILD`.
pkgname=i3wm-paw-manager
pkgver=0.4.0
pkgrel=1
pkgdesc="A setting manager for i3wm, picom, polybar and dunst"
arch=('any')
url="https://github.com/linuxkiller9000/i3wm-paw-manager"
license=('custom:Unlicense')
depends=('python' 'pyside6')
makedepends=('python-build' 'python-installer' 'python-setuptools' 'python-wheel')
optdepends=(
  'i3-wm: the window manager this app configures'
  'picom: the compositor this app configures'
  'polybar: the bar this app configures'
  'dunst: the notification daemon this app configures'
  'xorg-server-xvfb: headless X server for the checks the tests run'
)
source=("$pkgname-$pkgver.tar.gz::$url/archive/refs/tags/v$pkgver.tar.gz")
sha256sums=('05f3a102c90051f70c87b203b67afb8b180205954cbf019b274b93ce9b37400e')

build() {
  cd "$pkgname-$pkgver"
  python -m build --wheel --no-isolation
}

package() {
  cd "$pkgname-$pkgver"
  python -m installer --destdir="$pkgdir" dist/*.whl
  install -Dm644 LICENSE "$pkgdir/usr/share/licenses/$pkgname/LICENSE"
  install -Dm644 packaging/i3wm-paw-manager.desktop \
    "$pkgdir/usr/share/applications/i3wm-paw-manager.desktop"
  # The window looks for style.qss beside its own module first, so it has to
  # land there: site-packages/i3paw/ui/style.qss.
  local site
  site="$(python -c 'import sysconfig; print(sysconfig.get_paths()["purelib"])')"
  install -Dm644 style.qss "$pkgdir$site/i3paw/ui/style.qss"
}
