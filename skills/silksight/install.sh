#!/usr/bin/env bash
# install.sh — 把 silksight Skill 安装到宿主 skills 目录，并改写仓库路径。
#
# 用法：
#   bash install.sh --repo /path/to/silksight-agent
#   bash install.sh --repo ~/silksight-agent --dest ~/.claude/skills/silksight
#
# 幂等：重复执行会覆盖同名目标目录。
set -euo pipefail

SRC_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO=""
DEST="${HOME}/.dsh/skills/silksight"

while [[ $# -gt 0 ]]; do
  case "$1" in
    --repo) REPO="${2:-}"; shift 2 ;;
    --dest) DEST="${2:-}"; shift 2 ;;
    -h|--help) sed -n '2,12p' "${BASH_SOURCE[0]}"; exit 0 ;;
    *) echo "未知参数: $1" >&2; exit 2 ;;
  esac
done

if [[ -z "$REPO" ]]; then
  # 未指定时，若本脚本位于仓库内（skills/silksight）则自动推断
  CAND="$(cd "$SRC_DIR/../.." && pwd)"
  if [[ -f "$CAND/main.py" && -d "$CAND/src" ]]; then
    REPO="$CAND"
  fi
fi

if [[ -z "$REPO" || ! -f "$REPO/main.py" ]]; then
  cat >&2 <<'EOF'
✘ 找不到引擎仓库（需要包含 main.py 与 src/ 的 silksight-agent 目录）。

  bash install.sh --repo /path/to/silksight-agent
EOF
  exit 1
fi

REPO="$(cd "$REPO" && pwd)"
echo "引擎仓库: $REPO"
echo "安装目标: $DEST"

mkdir -p "$DEST"
cp "$SRC_DIR/SKILL.md"        "$DEST/SKILL.md"
cp "$SRC_DIR/ensure_editor.sh" "$DEST/ensure_editor.sh"
cp "$SRC_DIR/README.md"       "$DEST/README.md"
chmod +x "$DEST/ensure_editor.sh"

# 把 SKILL.md / README.md 中的 <SILKSIGHT_REPO> 占位符替换为实际仓库路径
python3 - "$DEST/SKILL.md" "$DEST/README.md" "$REPO" <<'PYEOF'
import sys
token = "<SILKSIGHT_REPO>"
repo = sys.argv[-1]
for path in sys.argv[1:-1]:
    with open(path, encoding="utf-8") as f:
        text = f.read()
    if token in text:
        with open(path, "w", encoding="utf-8") as f:
            f.write(text.replace(token, repo))
        print("已替换 %s -> %s (%s)" % (token, repo, path.split("/")[-1]))
PYEOF

# 提示虚拟环境
if [[ ! -x "$REPO/.venv/bin/python" ]]; then
  cat <<EOF

⚠ 未发现 $REPO/.venv/bin/python
  请先创建虚拟环境并安装依赖：
      cd "$REPO" && python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
EOF
fi

cat <<EOF

✔ 安装完成：$DEST
  下一步：bash "$DEST/ensure_editor.sh"   # 期望 connected:true
EOF
