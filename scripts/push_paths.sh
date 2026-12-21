#!/usr/bin/env bash
# push_paths.sh [--rebuild-book] <message> <branch> <path> [<path>...]
#
# Commits what the step has staged and pushes it to <branch>, in five tries.
# Run it AFTER `git add` and the must-change gate. Exits 0 when <branch> has
# the files, 1 after five lost tries. <message> is a `date` format, stamped at
# each commit: "data: scan %Y-%m-%d %H:%M UTC".
#
# Another job can push while this one works, so every try starts from the
# newest <branch> and puts this run's files back on top. Generated data is
# recomputed in full each run, so the latest run wins - which is only safe for
# files this run wrote. List those paths and no others.
#
# A failed fetch costs one try, not the run: 2026-12-19, a fetch of main hung
# for five minutes and failed, and under `bash -e` a bare fetch ends the step
# there, with everything the run had computed.
#
# --rebuild-book is for the workflows that commit the COMBINED book, a DERIVED
# file shared by every scan-group workflow (2026-07-20 evening incident): a run
# queued on an OLD checkout that loses the push race re-applies its STALE
# combined over marks a fresher run just committed (canonical per-market files
# stay correct; only the derived view diverges until the next run). Regenerate
# it from the CURRENT tree instead of trusting this run's snapshot.
#
# Everything is inside main(), and the last line exits: the reset below can
# replace this file while bash is still reading it.
set -eu

main() {
  local rebuild="" message branch sha i p
  if [ "${1:-}" = "--rebuild-book" ]; then rebuild=yes; shift; fi
  if [ "$#" -lt 3 ]; then
    echo "::error::usage: push_paths.sh [--rebuild-book] <message> <branch> <path> [<path>...]"
    return 2
  fi
  message="$1"
  branch="$2"
  shift 2

  git commit -m "$(date -u +"$message")"
  sha=$(git rev-parse HEAD)
  for i in 1 2 3 4 5; do
    if ! timeout 90 git fetch origin "$branch"; then
      echo "git fetch failed (try $i of 5) - retrying"; sleep $((i * 3)); continue
    fi
    git reset --hard "origin/$branch"
    for p in "$@"; do
      # TOP100 #42 - only ever REPLACE a path this run actually generated. The
      # old form ran `git rm` unconditionally and then let the checkout fail
      # silently into `|| true`, so any path present on the freshly-fetched
      # main but ABSENT from $sha was deleted, staged by the `git add -A`
      # below, and pushed. Nothing in the loop could tell that apart from an
      # intentional delete. It is not hypothetical: several listed paths exist
      # only sometimes (the unassigned book is written only when migration
      # finds strays), and every workflow in the scan group re-applies its own
      # list on top of a main that a sibling may have just written - so the
      # loop written to survive a push race could lose one instead. If $sha
      # does not have it, this run did not generate it, so main's copy is the
      # newer one: leave it.
      if git cat-file -e "$sha:$p" 2>/dev/null; then
        git rm -rq --ignore-unmatch -- "$p" 2>/dev/null || true
        git checkout "$sha" -- "$p"
      fi
    done
    if [ -n "$rebuild" ]; then python -m scanner.broker.vivek_run --rebuild-combined; fi
    git add -A
    if git diff --cached --quiet; then echo "Nothing new vs $branch."; return 0; fi
    git commit -m "$(date -u +"$message")"
    if git push origin "HEAD:$branch"; then echo "Pushed to $branch."; return 0; fi
    echo "Push race - retry $i"; sleep $((i * 3))
  done
  echo "Could not push after retries"
  return 1
}

main "$@"; exit $?
