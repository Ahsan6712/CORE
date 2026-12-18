#!/usr/bin/env sh
set -eu

CORE_REPO="https://github.com/Ahsan6712/CORE.git"
CORE_HOME="${CORE_HOME:-$HOME/.core}"
CORE_BIN_DIR="${CORE_BIN_DIR:-$HOME/.local/bin}"

echo "Installing CORE into $CORE_HOME ..."

if ! command -v python3 >/dev/null 2>&1; then
    echo "Error: python3 (3.12+) is required to install CORE." >&2
    exit 1
fi

if ! command -v git >/dev/null 2>&1; then
    echo "Error: git is required to install CORE." >&2
    exit 1
fi

if ! command -v clang >/dev/null 2>&1 && ! command -v gcc >/dev/null 2>&1; then
    echo "Warning: No C compiler (clang/gcc) found. Install Xcode CLT (macOS) or clang/gcc (Linux) to build native binaries." >&2
fi

if ! command -v nasm >/dev/null 2>&1; then
    echo "Note: nasm not found (optional). The default C11/-O3 backend works without it."
fi

mkdir -p "$CORE_HOME" "$CORE_BIN_DIR"

if [ -d "$CORE_HOME/compiler/.git" ]; then
    echo "Updating existing CORE installation..."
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
echo "  Home:   $CORE_HOME"

case ":$PATH:" in
    *":$CORE_BIN_DIR:"*) ;;
    *)
        echo ""
        echo "Add $CORE_BIN_DIR to your PATH (for example, in ~/.zshrc or ~/.bashrc):"
        echo "  export PATH=\"$CORE_BIN_DIR:\$PATH\""
        ;;
esac

echo ""
echo "Try it out:"
echo "  corec run $CORE_HOME/compiler/examples/production_showcase.core"
