#!/usr/bin/env bash
# Xóa dòng ghi công AI khỏi commit message trong khoảng <base>..<head>.
#
# Dòng bị xóa (không phân biệt hoa thường):
#   Co-Authored-By: ... Claude ... / ... anthropic.com ...
#   Claude-Session: ...
#   Generated with [Claude Code](...)  (kể cả có emoji 🤖 ở đầu)
# Giữ nguyên nội dung code, tác giả, ngày tác giả và ngày commit.
# Chỉ viết lại khi có commit cần sửa.
#
# Dùng: bash scripts/strip-ai-trailers.sh <base> [head]
#   (được .github/workflows/strip-ai-trailers.yml gọi sau mỗi lần push)
set -euo pipefail

base="${1:?cần commit gốc (base)}"
head="${2:-HEAD}"

PATTERN='^[[:space:]]*(co-authored-by:.*(claude|anthropic)|claude-session:|(🤖[[:space:]]*)?generated with \[?claude code)'

needs_fix=0
for c in $(git rev-list "$base..$head"); do
	if git log -1 --format=%B "$c" | grep -qiE "$PATTERN"; then
		needs_fix=1
		echo "Commit cần làm sạch: $(git log -1 --format='%h %s' "$c")"
	fi
done

if [ "$needs_fix" -eq 0 ]; then
	echo "Không có dòng ghi công AI trong $base..$head"
	exit 0
fi

export PATTERN
# msg-filter: bỏ các dòng khớp, rồi bỏ dòng trống thừa ở cuối message
FILTER_BRANCH_SQUELCH_WARNING=1 git filter-branch -f \
	--msg-filter '{ grep -viE "$PATTERN" || true; } | sed -e :a -e "/^\n*\$/{\$d;N;ba" -e "}"' \
	-- "$base..$head"

# filter-branch để lại bản sao lưu refs/original, không cần
git for-each-ref --format='%(refname)' refs/original/ | xargs -r -n1 git update-ref -d
echo "Đã làm sạch commit message"
