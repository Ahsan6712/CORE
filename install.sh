#!/usr/bin/env sh
set -eu

CORE_REPO="https://github.com/Ahsan6712/CORE.git"
CORE_VERSION="${CORE_VERSION:-v0.2.0}"
CORE_HOME="${CORE_HOME:-$HOME/.core}"
CORE_BIN_DIR="${CORE_BIN_DIR:-$HOME/.local/bin}"

OS="$(uname -s)"
ARCH="$(uname -m)"

mkdir -p "$CORE_HOME" "$CORE_BIN_DIR"

# Fast path: download standalone prebuilt binary (no Python, pip, or git required!)
if [ "$OS" = "Darwin" ] && [ "$ARCH" = "arm64" ]; then
    BIN_URL="https://github.com/Ahsan6712/CORE/releases/download/${CORE_VERSION}/corec-macos-arm64"
    echo "Downloading standalone CORE compiler ($CORE_VERSION, macOS arm64)..."
    curl -fsSL "$BIN_URL" -o "$CORE_BIN_DIR/corec"
    chmod +x "$CORE_BIN_DIR/corec"
    echo ""
    echo "CORE installed successfully (standalone binary, no Python required)!"
    echo "  Binary: $CORE_BIN_DIR/corec"
else
    echo "No prebuilt binary for ${OS}/${ARCH} yet; installing from source..."
    if ! command -v python3 >/dev/null 2>&1; then
        echo "Error: python3 (3.12+) is required to install CORE from source on ${OS}/${ARCH}." >&2
        exit 1
    fi
    if ! command -v git >/dev/null 2>&1; then
        echo "Error: git is required to install CORE from source on ${OS}/${ARCH}." >&2
        exit 1
    fi
    if [ -d "$CORE_HOME/compiler/.git" ]; then
        git -C "$CORE_HOME/compiler" pull --ff-only origin main
    else
        rm -rf "$CORE_HOME/compiler"
        git clone --depth 1 "$CORE_REPO" "$CORE_HOME/compiler"
    fi
    python3 -m venv "$CORE_HOME/.venv"
    "$CORE_HOME/.venv/bin/pip" install --quiet --upgrade pip
    "$CORE_HOME/.venv/bin/pip" install --quiet "$CORE_HOME/compiler"
    ln -sf "$CORE_HOME/.venv/bin/corec" "$CORE_BIN_DIR/corec"
    echo ""
    echo "CORE installed successfully!"
    echo "  Binary: $CORE_BIN_DIR/corec"
fi

case ":$PATH:" in
    *":$CORE_BIN_DIR:"*) ;;
    *)
        echo ""
        echo "Add $CORE_BIN_DIR to your PATH (for example, in ~/.zshrc or ~/.bashrc):"
        echo "  export PATH=\"$CORE_BIN_DIR:\$PATH\""
        ;;
esac

echo ""
echo "Write your first file (hello.core) and run:"
echo "  corec run hello.core"
