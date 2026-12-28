#!/bin/sh
# The sample repository of the dbt staging demo.
#
#   demo serve     create the repository on first use and serve it (read only)
#   demo fix       commit the fix for the failing validation to beta
#   demo release   merge beta into prod
#   demo log       show the commits of both branches
set -eu

REPO=/repos/shop
COMMITS=/demo/commits
WORK=/tmp/shop

export GIT_AUTHOR_NAME="Shop team" GIT_AUTHOR_EMAIL="shop@example.com"
export GIT_COMMITTER_NAME="$GIT_AUTHOR_NAME" GIT_COMMITTER_EMAIL="$GIT_AUTHOR_EMAIL"

# commit <folder> [hours ago]: adds the folder's files with its MESSAGE
commit() {
  cp -R "$COMMITS/$1/." "$WORK/"
  message=$(cat "$WORK/MESSAGE")
  rm "$WORK/MESSAGE"
  at="@$(($(date +%s) - ${2:-0} * 3600)) +0000"
  git -C "$WORK" add -A
  GIT_AUTHOR_DATE="$at" GIT_COMMITTER_DATE="$at" git -C "$WORK" commit -q -m "$message"
}

merge() {
  at="@$(($(date +%s) - ${1:-0} * 3600)) +0000"
  git -C "$WORK" checkout -q prod
  GIT_AUTHOR_DATE="$at" GIT_COMMITTER_DATE="$at" \
    git -C "$WORK" merge -q --no-ff -m "Merge beta into prod" beta
  git -C "$WORK" checkout -q beta
}

open_work() {
  rm -rf "$WORK"
  git clone -q "$REPO" "$WORK"
  git -C "$WORK" checkout -q prod
  git -C "$WORK" checkout -q beta
}

create() {
  rm -rf "$WORK" "$REPO.new"
  git init -q -b beta "$WORK"
  commit 01_models 72
  git -C "$WORK" branch prod
  commit 02_checks 50
  commit 03_revenue 26
  merge 25
  commit 04_compare 5
  commit 05_refunds 3
  git clone -q --bare "$WORK" "$REPO.new"
  # Lets readers download only the files they need.
  git -C "$REPO.new" config uploadpack.allowFilter true
  git -C "$REPO.new" config uploadpack.allowAnySHA1InWant true
  mv "$REPO.new" "$REPO"
}

case "${1:-}" in
  serve)
    [ -d "$REPO" ] || create
    exec git daemon --reuseaddr --export-all --base-path=/repos --listen=0.0.0.0 --port=9418 /repos
    ;;
  fix)
    open_work
    if git -C "$WORK" log --format=%s | grep -qxF "$(cat "$COMMITS/06_fix/MESSAGE")"; then
      echo "The fix is already on beta."
      exit 0
    fi
    commit 06_fix
    git -C "$WORK" push -q origin beta
    echo "Committed to beta: $(git -C "$WORK" log -1 --format='%h %s')"
    ;;
  release)
    open_work
    if git -C "$WORK" merge-base --is-ancestor beta prod; then
      echo "Prod already has everything from beta."
      exit 0
    fi
    merge
    git -C "$WORK" push -q origin prod
    echo "Merged beta into prod: $(git -C "$WORK" log -1 --format='%h %s' prod)"
    ;;
  log)
    git -C "$REPO" log --graph --oneline --decorate beta prod
    ;;
  *)
    echo "Use: demo fix | demo release | demo log" >&2
    exit 1
    ;;
esac
