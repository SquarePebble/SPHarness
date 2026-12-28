#!/bin/bash
# Creates a git worktree for parallel story/bugfix development.
#
# Usage: bash SPHarness/scripts/worktree-setup.sh <branch> <worktrees_dir> <base> <main_dir> <python>
# Result: <worktrees_dir>/<branch>/ on the branch <branch>, ready for development
#
# <branch> is the task branch, built by the caller (setup_task.py, from
# SPHarness/scripts/task_names.py): the script does not know how a task is named, and
# checks only that it is a plain directory name, since it removes <worktrees_dir>/<branch>.
#
# <worktrees_dir> is an absolute path, created with its parents when missing:
# the directory the project settings give. The script does not read
# the settings — it does not parse JSON — so its caller (setup_task.py)
# resolves them; see SPHarness/docs/settings.md.
#
# <base> is the task's base branch: a new branch starts from
# origin/<base>. The caller (setup_task.py) has checked that it exists on
# origin, and has just fetched origin; the script only checks that it is a
# branch name, and fetches <branch> alone, when it lacks its commits.
#
# <main_dir> is the main checkout and <python> the interpreter that runs setup_task.py,
# both absolute paths. What the harness is in a tree, and where the harness's
# environment goes, is asked of the two modules beside this script, harness_submodule.py
# and harness_env.py, which need no package. An answer that is none of their words, a
# crash included, stops the setup.
#
# When the setup succeeds, the worktree holds every commit that origin's <branch>
# has: a branch that origin alone has is taken from there, one that is behind is
# moved forward, in a worktree already set up too, its filled submodules with it, and
# a line `From origin: ` says so. When it cannot, at every run, the setup stops and
# drops nothing: commits on both sides, or uncommitted work in the way of the move.
# Commits that origin does not have are kept, and pushed by a new or rebuilt worktree;
# those of origin/<base> are no work of the task, and make no second side. A local branch
# that origin has not, and that holds nothing else, is a finished task's: it starts again
# from origin/<base>, and a line `From origin: ` says so.
#
# A worktree left half-made is removed and built again, unless something would be lost
# with it: uncommitted work, or commits and stashes made in one of its submodules that no
# branch of that submodule's origin has. Those are still in git's own directory when the
# worktree's was deleted by hand: its registration is not removed either, nor when it
# alone keeps a commit, made on no branch, the changes that a rebase or a merge set
# apart, or what was staged, there or in a submodule; nor when it is not found, since nothing
# could be checked. One deleted in the middle of a rebase or a bisect of the branch is
# rebuilt with the same checks. A directory with a git of its own, which is not the one of a
# worktree that git lists there, is never removed, whatever its branch: a repository cloned by hand, a worktree
# copied or moved by hand, another project's. The setup says how to.
#
# Every error is on stderr, which setup_task.py shows on a failure.
#
# In a new or rebuilt worktree whose branch records SPHarness as a git submodule,
# the script first fills it at the recorded commit: git leaves it empty. On a
# failure, the worktree is removed and its branch kept, as after a failed step of
# the project. A worktree already set up whose SPHarness is not filled is filled
# too, and kept whatever happens: a setup was killed, or its branch merged the
# commit that replaces a plain directory by the submodule. The caches of Python
# that this directory left are removed first; anything else there stops the
# setup, with nothing removed. Then the worktree's .sph/venv is linked to
# the main checkout's when that exists, then the script runs the project's brick, the main checkout's
# scripts/project/worktree.sh, when there is one
# (SPHarness/docs/project-scripts.md): what else a worktree takes from the main
# checkout is the project's. The brick gets this script's environment, which
# setup_task.py gives without the harness's.

set -euo pipefail

# Consolidate temp-file cleanup into a single EXIT trap. Each
# task below that needs a stderr-capture file pushes its mktemp result
# into TMPFILES; the trap rms them all on any exit path. This avoids the
# per-task-trap-overwrites-previous-trap foot-gun (bash only keeps one
# trap per signal).
TMPFILES=()
# shellcheck disable=SC2317  # invoked via trap, not directly
_sph_cleanup_tmpfiles() {
    if [ "${#TMPFILES[@]}" -gt 0 ]; then
        rm -f "${TMPFILES[@]}"
    fi
}
trap _sph_cleanup_tmpfiles EXIT

# The visible content of a directory, the first
# few offending names, one per line (empty when there is none).
# Exclusions:
#   - `.git` (exact): the tracked worktree's git dir/file.
#   - `.DS_Store` and the caches `__pycache__`, `.pytest_cache`,
#     `.mypy_cache`, `.ruff_cache`, `.tox`: transient files
#     a stale worktree dir is full of; they would otherwise false-positive
#     the content check and block recovery.
#   - Unless the second argument is `strict`: the tool dotfiles `.idea`,
#     `.vscode`, `.envrc`, `.python-version`, and `.venv`, `node_modules`.
#     A directory recreated without `.git` is checked
#     `strict` — a hand-written `.envrc` there is the user's, not clutter.
# Do NOT exclude `.gitignore`, `.gitattributes`, `.gitmodules` —
# if those are loose in a stale directory, the operator probably
# wants to know before we wipe them.
# Under pipefail, `head` closing the pipe early makes `find`
# die of SIGPIPE (status 141), which is not a failure here. Any other `find`
# failure fails the function: the check fails closed before an rm -rf.
_sph_visible_content() {
    local skip=(.git .DS_Store __pycache__ .pytest_cache .mypy_cache .ruff_cache .tox)
    if [ "${2:-}" != "strict" ]; then
        skip+=(.idea .vscode .envrc .python-version .venv node_modules)
    fi
    local args=() name
    for name in "${skip[@]}"; do
        args+=(! -name "$name")
    done
    { find "$1" -mindepth 1 -maxdepth 1 "${args[@]}" -print 2>/dev/null || [ $? -eq 141 ]; } | head -5
}

# Whether the index of the tree <1>, or its commit <2>, records SPHarness as a submodule:
# `yes` or `no`, as SPHarness/scripts/harness_submodule.py says it; it fails on any other
# answer, which is never taken for one of the two.
_sph_records_submodule() {
    local answer
    if answer="$("$PYTHON" "${SCRIPTS}/harness_submodule.py" recorded "$@")"; then
        case "$answer" in
            yes | no)
                echo "$answer"
                return 0
                ;;
        esac
    fi
    echo "Error: whether SPHarness/ is a submodule in $1 could not be read (${PYTHON} ${SCRIPTS}/harness_submodule.py recorded): fix what is said above, then run the setup again" >&2
    return 1
}

# Remove the worktree that this run created, whatever it holds; its branch is kept.
_sph_drop_worktree() {
    if ! git -C "$MAIN_DIR" worktree remove --force "$WORKTREE_DIR" >&2; then
        {
            echo "Warning: could not remove the worktree ${WORKTREE_DIR}; remove it before the next setup:"
            echo "  git worktree remove --force --force ${WORKTREE_DIR}"
        } >&2
    fi
}

# The harness's files in the worktree, where it is a submodule: its own copy, at
# the commit the index records, downloaded from its origin. On a failure, the
# worktree that this run created is removed: it is of no use. With `keep`, it is
# left: another run created it, and it may hold work. What follows `keep` goes
# to git.
# The address of a submodule is kept in the repository's configuration, which no
# update changes; the script does not either, since the user may have set it.
_sph_fill_harness() {
    if ! git -C "$WORKTREE_DIR" submodule update --init "${@:2}" SPHarness >&2; then
        [ "${1:-}" = "keep" ] || _sph_drop_worktree
        echo "Error: SPHarness/ could not be filled in ${WORKTREE_DIR} (git submodule update --init SPHarness): fix what git says above (when the address of the harness changed in .gitmodules: git submodule sync SPHarness, in the main checkout, once that one has the new .gitmodules), then run the setup again" >&2
        exit 1
    fi
}

# The same in a worktree already set up, when its submodule is not filled.
# Without a `.git` there, it may hold what the plain directory left, and git fills
# no directory that holds something: SPHarness/scripts/harness_submodule.py removes what
# Python alone wrote there; with anything else, it removes nothing.
_sph_refill_harness() {
    local harness="${WORKTREE_DIR}/SPHarness" recorded answer
    recorded="$(_sph_records_submodule "$WORKTREE_DIR")" || exit 1
    [ "$recorded" = "yes" ] || return 0
    if [ -e "${harness}/.git" ]; then
        # Only an interrupted fill leaves no script there. Its HEAD may already be
        # at the recorded commit, and git then writes no file unless it is forced.
        [ -e "${harness}/scripts" ] || _sph_fill_harness keep --force
        return 0
    fi
    answer="$("$PYTHON" "${SCRIPTS}/harness_submodule.py" empty "$WORKTREE_DIR")" || answer="failed"
    case "$answer" in
        emptied) ;;
        held$'\n'*)
            {
                echo "Error: SPHarness/ is now a submodule, and git cannot fill it in ${WORKTREE_DIR}, where it holds:"
                # Five are named.
                echo "$answer" | awk 'NR > 1 && NR < 7 { print "  " $0 } NR == 7 { print "  and more" }'
                if [ -e "${MOVE_UNFINISHED:-}" ]; then
                    # The worktree goes back to the directory, which that command would delete.
                    echo "Nothing was removed: move these files out of SPHarness/, then run the setup again."
                else
                    echo "Nothing was removed: move out what you want to keep, then run in ${WORKTREE_DIR}:"
                    echo "  rm -rf SPHarness && git submodule update --init SPHarness"
                fi
            } >&2
            exit 1
            ;;
        *)
            echo "Error: what the plain directory left in ${harness} could not be removed (${PYTHON} ${SCRIPTS}/harness_submodule.py empty): fix what is said above, then run the setup again" >&2
            exit 1
            ;;
    esac
    _sph_fill_harness keep
}

# What origin has of <branch>, asked to origin itself: the clone's
# refs/remotes/origin/<branch> outlives a branch deleted there. Sets ORIGIN_TIP,
# empty when origin has no such branch, else a commit that the clone has, and the
# number of commits that only one side has: ORIGIN_ONLY and LOCAL_ONLY, 0 when one of
# the two branches does not exist. A commit of origin/<base> is never LOCAL_ONLY:
# the task did not make it, and nothing loses it.
_sph_compare_with_origin() {
    local ref="refs/heads/${BRANCH}" listed
    ORIGIN_ONLY=0
    LOCAL_ONLY=0
    if ! listed="$(git -C "$MAIN_DIR" ls-remote origin "$ref")"; then
        echo "Error: could not ask origin for ${BRANCH} (git ls-remote origin ${ref}): fix what git says above, then run the setup again" >&2
        exit 1
    fi
    # The exact ref: git also lists one that ends with it.
    ORIGIN_TIP="$(echo "$listed" | awk -v ref="$ref" '$2 == ref { print $1 }')"
    [ -n "$ORIGIN_TIP" ] || return 0
    if ! git -C "$MAIN_DIR" cat-file -e "${ORIGIN_TIP}^{commit}" 2>/dev/null \
        && ! git -C "$MAIN_DIR" fetch --no-recurse-submodules origin "$ref" >&2; then
        echo "Error: could not fetch ${BRANCH} from origin (git fetch origin ${ref}): fix what git says above, then run the setup again" >&2
        exit 1
    fi
    git -C "$MAIN_DIR" show-ref --verify --quiet "$ref" || return 0
    if ! ORIGIN_ONLY="$(git -C "$MAIN_DIR" rev-list --count "$ORIGIN_TIP" "^${ref}")" \
        || ! LOCAL_ONLY="$(git -C "$MAIN_DIR" rev-list --count "$ref" "^${ORIGIN_TIP}" "^origin/${BASE}")"; then
        echo "Error: could not compare the local ${BRANCH} with origin's (${ORIGIN_TIP}): fix what git says above, then run the setup again" >&2
        exit 1
    fi
}

# The submodules that the worktree's branch records and that are filled there, or those of
# the repository <1> when it is given, one path per line. The others are left empty: filling them is the project's step. A repository
# committed by accident is recorded as a submodule too, but .gitmodules does not name it,
# and git refuses it: it is none.
_sph_filled_submodules() {
    local path tree="${1:-$WORKTREE_DIR}"
    _sph_recorded_repositories "$tree" | while IFS= read -r path; do
        if [ -e "${tree}/${path}/.git" ] && [ -n "$(_sph_declared "$path" "$tree")" ]; then
            echo "$path"
        fi
    done
}

# The paths that the index of the repository <1> records with the mode of a submodule.
_sph_recorded_repositories() {
    git -C "$1" -c core.quotePath=false ls-files -s | awk -F '\t' '/^160000 / { print $2 }'
}

# The name that .gitmodules gives to the submodule at <1>, in the worktree or in the repository
# <2>; nothing when it has none.
_sph_declared() {
    git -C "${2:-$WORKTREE_DIR}" config -f .gitmodules --fixed-value --get-regexp '^submodule\..*\.path$' "$1" 2>/dev/null \
        | sed -n '1{s/^submodule\.//;s/\.path .*$//;p;}' || true
}

# The command that brings the submodules given, one path per line, to the commits that
# the branch records; nothing for none.
_sph_submodules_command() {
    local path paths=""
    while IFS= read -r path; do
        [ -z "$path" ] || paths+=" $(printf '%q' "$path")"
    done <<<"$1"
    [ -z "$paths" ] || echo "git submodule update --init --recursive --${paths}"
}

# The submodules of a worktree already set up at the commits that its branch records:
# those that are filled, and the harness.
_sph_submodules_follow() {
    local path paths=() commit
    _sph_refill_harness
    while IFS= read -r path; do
        [ -z "$path" ] || paths+=("$path")
    done <<<"$(_sph_filled_submodules)"
    [ "${#paths[@]}" -gt 0 ] || return 0
    # `git submodule update` replaces an ignored file that the new version tracks, without
    # a word: each one is checked out here first, which refuses it.
    for path in "${paths[@]}"; do
        commit="$(git -C "$WORKTREE_DIR" rev-parse ":${path}")"
        [ "$(git -C "${WORKTREE_DIR}/${path}" rev-parse HEAD)" != "$commit" ] || continue
        # A commit that cannot be downloaded is said by the update below.
        _sph_has_commit "$path" "$commit" || git -C "${WORKTREE_DIR}/${path}" fetch --quiet 2>/dev/null || true
        _sph_has_commit "$path" "$commit" || git -C "${WORKTREE_DIR}/${path}" fetch --quiet origin "$commit" 2>/dev/null || true
        if _sph_has_commit "$path" "$commit" \
            && ! git -C "${WORKTREE_DIR}/${path}" checkout --quiet --detach --no-overwrite-ignore "$commit" >&2; then
            echo "Error: ${path}/ could not be brought to the commit that ${BRANCH} records: git says why above. Put the files that it names aside, then run the setup again" >&2
            exit 1
        fi
    done
    # `init`: git skips, without a word, one that a `git submodule deinit` elsewhere
    # took out of the configuration, which the worktrees share.
    if ! git -C "$WORKTREE_DIR" submodule --quiet init -- "${paths[@]}" >&2 \
        || ! git -C "$WORKTREE_DIR" submodule update --recursive -- "${paths[@]}" >&2; then
        {
            echo "Error: the submodules of ${WORKTREE_DIR} could not be brought to the commits that ${BRANCH} records (${paths[*]}): fix what git says above, then run the setup again"
            for path in "${paths[@]}"; do
                _sph_say_new_address "$path"
            done
        } >&2
        exit 1
    fi
}

# The way out when the submodule at <1> has another address in the .gitmodules of the
# worktree than in its own copy, which git goes on asking: no checkout has that file once
# the worktree is put back. The script changes no address: the user may have set it.
_sph_say_new_address() {
    local address
    address="$(git -C "$WORKTREE_DIR" config -f .gitmodules --get "submodule.$(_sph_declared "$1").url" || true)"
    [ "$address" != "$(git -C "${WORKTREE_DIR}/$1" remote get-url origin 2>/dev/null || true)" ] || return 0
    case "$address" in
        # Relative to the project's own address, which git resolves by itself.
        "" | ./* | ../*) address="<its new address>" ;;
        *) address="$(printf '%q' "$address")" ;;
    esac
    echo "If the address of $1 changed in .gitmodules, give it to the copy that is there first:"
    echo "  git -C $(printf '%q' "${WORKTREE_DIR}/$1") remote set-url origin ${address}"
}

# Whether the submodule at <1>, in the worktree, has the commit <2>.
_sph_has_commit() {
    git -C "${WORKTREE_DIR}/$1" cat-file -e "$2^{commit}" 2>/dev/null
}

# Stop when each side has commits that the other has not: what to keep is the user's.
_sph_refuse_both_sides() {
    [ "$ORIGIN_ONLY" -gt 0 ] && [ "$LOCAL_ONLY" -gt 0 ] || return 0
    local submodules
    # A rebase moves the commits that the branch records, not the files of its submodules.
    submodules="$(_sph_submodules_command "$(_sph_filled_submodules)")"
    {
        echo "Error: origin/${BRANCH} has commits not in local ${BRANCH}, which has commits not on origin."
        echo "  Only on origin: ${ORIGIN_ONLY}, up to ${ORIGIN_TIP}"
        echo "  Only here:      ${LOCAL_ONLY}, up to $(git -C "$MAIN_DIR" rev-parse "refs/heads/${BRANCH}")"
        echo "Nothing was dropped. Bring them together, then run the setup again:"
        echo "  cd ${WORKTREE_DIR} && git fetch && git rebase origin/${BRANCH}${submodules:+ && ${submodules}}"
    } >&2
    exit 1
}

# What came from origin, in one line: <1>, what became of the branch.
# setup_task.py (_from_origin) reads this line and shows it: keep its first words in step.
# On stderr too, which it shows when a later step fails: the next setup has nothing left
# to move, and says nothing.
_sph_say_from_origin() {
    echo "From origin: ${BRANCH} $1"
    echo "From origin: ${BRANCH} $1" >&2
}

# setup_task.py (_moved) reads the two commits at the end of this line: keep them in step.
_sph_say_moved_forward() {
    _sph_say_from_origin "moved forward by $(_sph_commits "$1..$2"), from $(_sph_short "$1") to $(_sph_short "$2")"
}

# The number of commits of the range <1>, in words.
_sph_commits() {
    local count
    count="$(git -C "$MAIN_DIR" rev-list --count "$1")"
    [ "$count" -eq 1 ] && echo "1 commit" || echo "${count} commits"
}

_sph_short() {
    git -C "$MAIN_DIR" rev-parse --short "$1"
}

# Bring a worktree already set up, which lacks commits of origin's, to origin's tip.
# Uncommitted work stops the move: any change of a tracked file, a submodule included,
# or an untracked or ignored file that git would overwrite. The submodules then follow
# their branch; when one cannot, the worktree goes back: left there, it would look up
# to date with an old harness. MOVE_UNFINISHED, which holds the commit left and the one
# to reach, stays when the setup is killed in between.
_sph_move_forward() {
    local before changes files path others=(.)
    before="$(git -C "$WORKTREE_DIR" rev-parse HEAD)"
    # A repository that .gitmodules does not name stays as it is, whatever its commit.
    while IFS= read -r path; do
        [ -z "$path" ] || [ -n "$(_sph_declared "$path")" ] || others+=(":(exclude,literal)${path}")
    done <<<"$(_sph_recorded_repositories "$WORKTREE_DIR")"
    changes="$(git -C "$WORKTREE_DIR" status --porcelain --untracked-files=no --ignore-submodules=untracked -- "${others[@]}")"
    if [ -n "$changes" ]; then
        {
            _sph_say_not_moved
            echo "It holds uncommitted changes:"
            echo "$changes" | sed 's/^/  /'
            echo "Nothing was changed. Commit what is yours or put it aside, then run the setup again."
            _sph_say_strayed_submodules
        } >&2
        exit 1
    fi
    files="$(git -C "$WORKTREE_DIR" status --porcelain)"
    # Every submodule is at its recorded commit: the next setup may bring them to one.
    echo "$before $ORIGIN_TIP" >"$MOVE_UNFINISHED"
    # `checkout -B`, not `merge --ff-only`: the branch may hold commits of the base.
    if ! git -C "$WORKTREE_DIR" checkout --quiet --no-overwrite-ignore --no-recurse-submodules --no-track \
        -B "$BRANCH" "$ORIGIN_TIP" >&2; then
        if [ "$(git -C "$WORKTREE_DIR" rev-parse HEAD)" != "$before" ]; then
            # Git answers with the status of a post-checkout hook, once the files are moved.
            echo "Error: ${WORKTREE_DIR} was moved to origin/${BRANCH}, but the repository's post-checkout hook failed: fix what it says above, then run the setup again" >&2
            _sph_move_back "$before"
            exit 1
        fi
        rm -f "$MOVE_UNFINISHED"
        {
            _sph_say_not_moved
            echo "Git says why above."
            if [ "$(git -C "$WORKTREE_DIR" status --porcelain)" = "$files" ]; then
                echo "Nothing was changed. Commit what is yours or put it aside, then run the setup again."
            else
                echo "The branch did not move, but git had written some of origin's files. This lists them, to undo before you run the setup again:"
                echo "  git -C ${WORKTREE_DIR} status"
            fi
        } >&2
        exit 1
    fi
    if ! (_sph_submodules_follow); then
        _sph_move_back "$before"
        exit 1
    fi
    _sph_say_moved_forward "$before" "$ORIGIN_TIP"
    rm -f "$MOVE_UNFINISHED"
}

# Stop, before the move that a killed setup left is finished, when a submodule of the
# repository <1>, which is at <2> in the worktree, is at a commit that this one records
# nowhere: not in its index, nor in the commits that follow, for the worktree the one left
# and the one to reach. It was made or taken there since, and the submodules, the nested
# ones too, are about to be brought to their recorded commits, which would take it out of
# sight.
_sph_refuse_own_commits() {
    local tree="$1" at="$2" path there known commit
    shift 2
    while IFS= read -r path; do
        [ -n "$path" ] || continue
        # Without its scripts, the harness was never filled: its HEAD is nobody's work.
        [ "${at}${path}" != "SPHarness" ] || [ -e "${tree}/SPHarness/scripts" ] || continue
        there="$(git -C "${tree}/${path}" rev-parse HEAD)"
        known=("$(git -C "$tree" rev-parse ":${path}")")
        for commit in "$@"; do
            [ -z "$commit" ] || known+=("$(git -C "$tree" rev-parse --verify --quiet "${commit}:${path}" || true)")
        done
        case " ${known[*]} " in
            *" $there "*)
                _sph_refuse_own_commits "${tree}/${path}" "${at}${path}/" "${known[@]}"
                continue
                ;;
        esac
        {
            echo "Error: an earlier setup was stopped before it brought ${at}${path}/ to its recorded commit, and ${at}${path}/ is now at a commit that is recorded nowhere: ${there}"
            echo "Nothing was changed. To keep it, record it in the repository around it, then run the setup again:"
            echo "  cd $(printf '%q' "$tree") && git add -- $(printf '%q' "$path") && git commit"
            echo "To leave it for the one that is recorded, run this first:"
            echo "  cd $(printf '%q' "$tree") && $(_sph_submodules_command "$path")"
        } >&2
        exit 1
    done <<<"$(_sph_filled_submodules "$tree")"
}

# Finish the move that a killed setup left: the submodules, then the line that it did
# not say. When it cannot, the worktree stays there, as this setup found it.
_sph_finish_move() {
    local before="" reached=""
    read -r before reached <"$MOVE_UNFINISHED" || true
    _sph_refuse_own_commits "$WORKTREE_DIR" "" "$before" "$reached"
    _sph_submodules_follow
    # Killed before the move itself, the worktree is still at the commit it had.
    if [ -n "$reached" ] && git -C "$WORKTREE_DIR" merge-base --is-ancestor "$reached" HEAD; then
        _sph_say_moved_forward "$before" "$reached"
    fi
    rm -f "$MOVE_UNFINISHED"
}

_sph_say_not_moved() {
    echo "Error: ${WORKTREE_DIR} is behind origin/${BRANCH} (commits missing here: ${ORIGIN_ONLY}) and could not be moved forward."
}

# The submodules that a plain pull leaves behind: git calls each one a change, and a
# commit would record the old version.
_sph_say_strayed_submodules() {
    local path strayed=""
    while IFS= read -r path; do
        [ -z "$path" ] || [ "$(git -C "${WORKTREE_DIR}/${path}" rev-parse HEAD)" = "$(git -C "$WORKTREE_DIR" rev-parse ":${path}")" ] \
            || strayed+="${path}"$'\n'
    done <<<"$(_sph_filled_submodules)"
    [ -n "$strayed" ] || return 0
    echo "A submodule is not at the commit that ${BRANCH} records. Unless this task moved it, do not commit it, bring it there:"
    echo "  cd ${WORKTREE_DIR} && $(_sph_submodules_command "$strayed")"
}

# Undo a move that could not be finished: to the commit that the worktree had, <1>.
_sph_move_back() {
    local harness="${WORKTREE_DIR}/SPHarness" recorded="yes"
    [ ! -f "${harness}/.git" ] || recorded="$(_sph_records_submodule "$WORKTREE_DIR" "$1")" || exit 1
    # The harness was a plain directory, and this run cloned the submodule in its place,
    # where nothing else was left: git puts the directory back only without it.
    if [ "$recorded" = "no" ]; then
        rm -rf "$harness"
        mkdir "$harness"
    fi
    if ! git -C "$WORKTREE_DIR" reset --quiet --keep --no-recurse-submodules "$1" >&2; then
        echo "Error: the worktree could not be put back at the commit it had: git -C ${WORKTREE_DIR} reset --keep $1" >&2
        return 0
    fi
    # Those that had followed, back to commits that they have.
    (_sph_submodules_follow) || return 0
    rm -f "$MOVE_UNFINISHED"
    echo "The worktree is back at the commit it had, $1." >&2
}

# Stop before a worktree is removed, whose directory in git is <2>, when one of its
# submodules holds commits or stashes that no branch of its origin has: their repositories
# go with the worktree. Git keeps them in <2>/modules, a nested one below its parent's, even
# once the directory <1> of the worktree is gone; a repository committed by accident keeps
# its own in <1>. When <1> is no worktree but a repository cloned there by hand, its own
# commits and stashes go too, and are read as well. What <2> alone keeps of the worktree itself is
# named in the same error, whose last command drops all of it.
_sph_refuse_unpublished() {
    local repo path count origin first="" found=""
    while IFS= read -r repo; do
        # The name also ends the references and the logs of a repository.
        [ -d "${repo%/HEAD}/objects" ] || continue
        repo="${repo%/HEAD}"
        count="$(_sph_count_unpublished "$repo" "$2")" || _sph_unread "$repo"
        [ "$count" -gt 0 ] || continue
        origin="as far as this copy knows"
        # A commit may have been pushed from elsewhere, or its branch fetched long ago.
        if _sph_in "$repo" config --get remote.origin.url >/dev/null; then
            # Every branch: the copy may follow one alone, as a shallow one does.
            if _sph_in "$repo" fetch --quiet --no-recurse-submodules origin '+refs/heads/*:refs/remotes/origin/*' >&2; then
                count="$(_sph_count_unpublished "$repo" "$2")" || _sph_unread "$repo"
                [ "$count" -gt 0 ] || continue
            else
                origin="as far as this copy knows: its origin could not be read (git says why above), and they may be there. Make it answer first, and drop nothing"
            fi
        fi
        path="${repo#"$2/modules/"}"
        path="${path#"$1/"}"
        path="${path%/.git}/"
        [ "$repo" != "$1/.git" ] || path="the repository itself"
        found+="$(_sph_say_unpublished "$repo" "$2" "$path" "$count" "$origin")"$'\n'
    done <<<"$(
        # A directory, where a worktree has a file: another repository, cloned here by hand.
        [ ! -d "$1/.git" ] || echo "$1/.git/HEAD"
        [ ! -d "$2/modules" ] || find "$2/modules" -name HEAD -type f
        [ ! -e "$1/.git" ] || git -C "$1" -c core.quotePath=false ls-files -s | awk -F '\t' '/^160000 / { print $2 }' \
            | while IFS= read -r path; do
                [ ! -d "$1/${path}/.git" ] || echo "$1/${path}/.git/HEAD"
            done
    )"
    # In a repository cloned by hand, they are read above.
    [ -d "$1/.git" ] || found+="$(_sph_say_kept_alone "$2" "$1")"
    [ -n "$found" ] || return 0
    {
        if _sph_is_no_worktree "$1"; then
            echo "Error: $1 has a git of its own, which is not the one of a worktree that git lists there, and holds work that was never pushed. Nothing was removed."
            printf '%s\n' "${found%$'\n'}"
            _sph_say_how_to_remove "$1"
            exit 1
        fi
        echo "Error: the worktree $1 is only partly there, and would be removed to be built again, with work that was never pushed. Nothing was removed."
        printf '%s\n' "${found%$'\n'}"
        [ ! -e "$1" ] || [ -e "$1/.git" ] || first=", once what you want to keep is moved out of it"
        echo "Then run the setup again. To drop them instead, with all that it holds${first}: $(_sph_drop_command "$1")"
    } >&2
    exit 1
}

# Whether the directory <1> has a git of its own that is not the one of a worktree that git lists
# there. Before IS_TRACKED_WORKTREE is set, <1> is a listed worktree that lost its own.
_sph_is_no_worktree() {
    [ -e "$1/.git" ] && [ "${IS_TRACKED_WORKTREE:-yes}" = "no" ]
}

# The way out for such a directory, <1>.
_sph_say_how_to_remove() {
    echo "If it is another project's, do not remove it: give this one another directory (worktrees_dir, in SPHarness/docs/settings.md)."
    echo "Otherwise, move out of it what you want to keep, the files that git ignores included, then remove it:"
    echo "  rm -rf $(printf '%q' "$1")"
    echo "Then run the setup again: it builds the worktree of the task there."
}

# The command that drops the worktree listed at <1>, with all that it holds.
_sph_drop_command() {
    local remove quoted
    quoted="$(printf '%q' "$1")"
    remove="git -C $(printf '%q' "$MAIN_DIR") worktree remove --force ${quoted}"
    # Git refuses to remove a worktree whose directory is there without its `.git`.
    if [ -e "$1" ] && [ ! -e "$1/.git" ]; then remove="rm -rf ${quoted} && ${remove}"; fi
    echo "$remove"
}

# What git's directory <1> of the worktree <2> alone keeps, and how to save it: the commit where a
# rebase or a bisect started, HEAD, and the commits marked in a bisect, on no branch; the changes that a
# rebase or a merge set apart; and, once the worktree has lost its `.git`, what was staged (`git status`
# answers for one that is there). A commit that comes with one already named is not named again.
_sph_say_kept_alone() {
    local place tip count what less=(--branches --remotes)
    for place in rebase-merge/orig-head rebase-apply/orig-head BISECT_START HEAD \
        $(_sph_in "$1" for-each-ref --format='%(refname)' refs/bisect) \
        MERGE_AUTOSTASH rebase-merge/autostash rebase-apply/autostash index; do
        tip="$place"
        case "$place" in
            HEAD) what="the last commit" ;;
            refs/bisect/*) what="a commit marked in a bisect" ;;
            index)
                [ ! -e "$2/.git" ] || continue
                tip="$(_sph_staged_commit "$1")" || _sph_unread "$1/index"
                [ -n "$tip" ] || continue
                what="what was staged, in a commit made for you to save it"
                ;;
            *)
                case "$place" in
                    */orig-head | BISECT_START) what="the commit where a rebase or a bisect started" ;;
                    *) what="the changes that git set apart for a rebase or a merge" ;;
                esac
                if [ "$place" != "MERGE_AUTOSTASH" ]; then
                    [ -f "$1/${place}" ] || continue
                    tip="$(cat "$1/${place}")"
                fi
                ;;
        esac
        # There is none, or HEAD is on a branch with no commit.
        tip="$(_sph_in "$1" rev-parse --verify --quiet "$tip")" || continue
        count="$(_sph_in "$1" rev-list --count "$tip" --not "${less[@]}")" || _sph_unread "$1"
        [ "$count" -gt 0 ] || continue
        less+=("$tip")
        echo "In the worktree itself, on no branch, ${what}: $(_sph_in "$1" log -1 --format='%h %s' "$tip")"
        echo "Save it, if you want to keep it, on a new branch:"
        echo "  git --git-dir=$(printf '%q' "$1") branch <new branch> ${tip}"
    done
}

# The git command in progress in the worktree whose directory in git is <1>, one that `--continue`
# and `--abort` end; nothing for none, nor for a bisect. A rebase may hold the marks of the others.
_sph_in_progress() {
    if [ -f "$1/rebase-merge/head-name" ] || [ -f "$1/rebase-apply/head-name" ]; then
        echo "rebase"
    elif [ -f "$1/rebase-apply/applying" ]; then
        echo "am"
    elif [ -f "$1/MERGE_HEAD" ]; then
        echo "merge"
    elif [ -f "$1/CHERRY_PICK_HEAD" ] || grep -q '^pick ' "$1/sequencer/todo" 2>/dev/null; then
        echo "cherry-pick"
    elif [ -f "$1/REVERT_HEAD" ] || grep -q '^revert ' "$1/sequencer/todo" 2>/dev/null; then
        echo "revert"
    fi
}

# What is staged in the repository <1>, whose files are gone: a commit on no branch, written here;
# nothing when HEAD has it all. The same content gives the same commit: the next run finds the
# one that was saved.
_sph_staged_commit() {
    local index tree="" head
    # A setup killed before it wrote the files left none.
    [ -e "$1/index" ] || return 0
    # Git writes in the index it reads: it is given a copy. Not in TMPFILES: the trap does not
    # see what is added there in a `$(…)`.
    index="$(mktemp -t worktree-setup.XXXXXX)" || return 1
    if cp "$1/index" "$index"; then
        tree="$(_sph_index_tree "$1" "$index")" || tree=""
    fi
    rm -f "$index"
    [ -n "$tree" ] || return 1
    # Empty, there is nothing to save: git empties the one of a submodule that a checkout took away.
    [ -n "$(_sph_in "$1" ls-tree "$tree")" ] || return 0
    if head="$(_sph_in "$1" rev-parse --verify --quiet HEAD)"; then
        [ "$(_sph_in "$1" rev-parse "${head}^{tree}")" != "$tree" ] || return 0
    fi
    GIT_AUTHOR_NAME="worktree-setup" GIT_AUTHOR_EMAIL="worktree-setup@localhost" GIT_AUTHOR_DATE="@0 +0000" \
        GIT_COMMITTER_NAME="worktree-setup" GIT_COMMITTER_EMAIL="worktree-setup@localhost" GIT_COMMITTER_DATE="@0 +0000" \
        _sph_in "$1" commit-tree "$tree" ${head:+-p "$head"} -m "Staged, then its files were deleted by hand"
}

# The tree of the index <2>, a copy of the one of the repository <1>. Git writes none with a path in
# conflict: each one is taken out, then put back as HEAD has it, its stage 2, if it has one.
_sph_index_tree() {
    export GIT_INDEX_FILE="$2"
    _sph_in "$1" ls-files -u \
        | awk -F '\t' '{ split($1, entry, " ") }
            $2 != path { path = $2; print "0 " entry[2] "\t" path }
            entry[3] == 2 { print entry[1] " " entry[2] "\t" path }' \
        | _sph_in "$1" update-index --index-info || return 1
    _sph_in "$1" write-tree
}

# Whether the files of the submodule whose repository is <1> are gone: its index then holds alone what
# was staged, and `git status`, around it, says nothing of it. A repository in its own `.git` has them.
_sph_has_no_files() {
    local tree
    [ "${1##*/}" != ".git" ] || return 1
    tree="$(_sph_in "$1" config core.worktree)" || return 0
    case "$tree" in
        /*) ;;
        *) tree="$1/${tree}" ;;
    esac
    [ ! -e "${tree}/.git" ]
}

# What <4> commits of the submodule <3>, whose repository is <1>, are, and how to save them.
_sph_say_unpublished() {
    local tips less staged
    _sph_unpublished_range "$1" "$2"
    echo "In $3, $4 commit(s), stashes included, that are on no branch of its origin, $5:"
    # On its own line: the others are cut at five.
    [ -z "$staged" ] || _sph_in "$1" log -1 --format='  %h %s' "$staged" --not "${less[@]}"
    _sph_in "$1" log --ignore-missing --format='  %h %s' "${tips[@]}" --not "${less[@]}" | head -5 || true
    echo "Save each one that you want to keep:"
    echo "  git --git-dir=$(printf '%q' "$1") --work-tree=. push origin <commit>:refs/heads/<new branch>"
}

# Git in the repository <1> of a submodule, whose own directory may be gone: git, which looks
# for it, is given another one. For commands that touch no file.
_sph_in() {
    git -C "$MAIN_DIR" --git-dir="$1" --work-tree="$MAIN_DIR" "${@:2}"
}

_sph_unread() {
    echo "Error: the work kept in $1 could not be read: fix what git says above, then run the setup again. Nothing was removed." >&2
    exit 1
}

# How many commits the repository <1> of a submodule holds that no branch of its origin has, as
# far as its copy knows; the worktree's directory in git is <2>.
_sph_count_unpublished() {
    local tips less staged
    _sph_unpublished_range "$1" "$2" || return 1
    _sph_in "$1" rev-list --count --ignore-missing "${tips[@]}" ${staged:+"$staged"} --not "${less[@]}"
}

# The commits to look at, `tips`, the ones that are published, `less`, and the one of what is
# `staged` in a submodule whose files are gone, if any: all are the caller's. As in SPHarness/scripts/harness_submodule.py (unpublished) and pr_ready.py
# (harness_unpushed), what origin/<base> records, now or where the task left it, is no work of
# the task; nor is what the repository around a nested one records. A commit recorded for
# another submodule is not in this repository, and counts for nothing.
_sph_unpublished_range() {
    local stashes commit head fork around="${1%/modules/*}"
    tips=(--branches) less=(--remotes=origin) staged=""
    # A clone cut before its end has no HEAD.
    ! _sph_in "$1" rev-parse --verify --quiet HEAD >/dev/null || tips+=(HEAD)
    # The reference of the stashes holds the last one only.
    stashes="$(_sph_in "$1" stash list --format=%H)" || return 1
    if _sph_has_no_files "$1"; then
        staged="$(_sph_staged_commit "$1")" || return 1
    fi
    head="$(_sph_in "$2" rev-parse --verify --quiet HEAD || true)"
    for commit in $stashes $(_sph_recorded_commits "$MAIN_DIR/.git" "$head"); do
        ! _sph_in "$1" cat-file -e "${commit}^{commit}" 2>/dev/null || tips+=("$commit")
    done
    fork="$(git -C "$MAIN_DIR" merge-base "${head:-HEAD}" "origin/${BASE}" 2>/dev/null || true)"
    for commit in $(_sph_recorded_commits "$MAIN_DIR/.git" "origin/${BASE}") $(_sph_recorded_commits "$MAIN_DIR/.git" "$fork"); do
        less+=("$commit")
    done
    [ "$around" = "$1" ] || [ "$around" = "$2" ] || for commit in $(_sph_recorded_commits "$around" HEAD); do
        less+=("$commit")
    done
}

# The commits that the commit <2> of the repository <1> records for its submodules.
_sph_recorded_commits() {
    [ -z "$2" ] || _sph_in "$1" ls-tree -r "$2" 2>/dev/null | awk '$2 == "commit" { print $3 }' || true
}

USAGE="Usage: $0 <branch> <worktrees_dir> <base> <main_dir> <python>"
if [ $# -ne 5 ]; then
    echo "$USAGE" >&2
    exit 1
fi

# The branch names the worktree's directory, which this script removes to build it
# again: a name that could lead out of the worktrees directory is refused.
case "$1" in
    "" | */* | .* | -*)
        echo "$USAGE" >&2
        echo "Error: '$1' is not a plain directory name" >&2
        exit 1
        ;;
esac
BRANCH="$1"

# The base is a branch name, printed back by git as it is given.
if [ -z "$3" ] || [ "$(git check-ref-format --branch "$3" 2>/dev/null || true)" != "$3" ]; then
    echo "$USAGE" >&2
    echo "Error: '$3' is not a valid base branch name" >&2
    exit 1
fi
BASE="$3"

# The three paths are resolved by the caller.
for given in "$2" "$4" "$5"; do
    case "$given" in
        /*) ;;
        *)
            echo "Error: the worktrees directory, the main checkout and the Python must be absolute paths, got '${given}'" >&2
            exit 1
            ;;
    esac
done
WORKTREES_DIR="$2"
MAIN_DIR="$4"
PYTHON="$5"
SCRIPTS="$(cd "$(dirname "$0")" && pwd)"

mkdir -p "$WORKTREES_DIR"
# Use the verbatim form for `git worktree add` — git records this exact
# path in `worktree list --porcelain`. Also compute the canonical form
# (`pwd -P` resolves symlinks like macOS's /var → /private/var). The
# membership check below accepts either representation, because git's
# own canonicalization rules vary across versions and platforms — and
# `pwd -P` alone diverges from `git worktree add`'s recorded path on
# macOS, breaking the membership match and triggering an unsafe
# `rm -rf` against a live tracked worktree.
WORKTREES_DIR_CANON="$(cd "$WORKTREES_DIR" && pwd -P)"
# `%/`: a worktrees directory of "/" gives "/<prefix>_<N>", not "//<prefix>_<N>".
WORKTREE_DIR="${WORKTREES_DIR%/}/${BRANCH}"
WORKTREE_DIR_CANON="${WORKTREES_DIR_CANON%/}/${BRANCH}"

# Whether the worktree of the registration <1> is in the middle of a rebase or a bisect of
# <branch>: git then lists it on no branch.
_sph_rebases_or_bisects_branch() {
    local name
    for name in "$1/rebase-merge/head-name" "$1/rebase-apply/head-name"; do
        if [ -f "$name" ] && [ "$(cat "$name")" = "refs/heads/${BRANCH}" ]; then return 0; fi
    done
    [ -f "$1/BISECT_LOG" ] && [ "$(cat "$1/BISECT_START" 2>/dev/null)" = "$BRANCH" ]
}

# The worktree of <branch> moved by hand into the directory given.
# Its `.git` file still points at its registration in this repository, which
# git lists at the old place: `git worktree repair` relinks it, so the block
# below finds it set up instead of wiping it as a stale directory. Only when
# the registration is this repository's, holds <branch>, or a rebase or a bisect of it, and its
# old place is gone (a copy, not a move, is left to the block below). One that git
# cannot read where it is, whatever it holds, is told to be moved back: it has a submodule, or
# relative paths and no such branch.
# Both paths may be relative (`worktree.useRelativePaths`, git 2.48+):
# the `gitdir:` line to the worktree, the registration's `gitdir` to itself.
# Written relative to the old place, the `gitdir:` line no longer
# resolves after a move to another depth; the registration is then found by
# its name under this repository's worktrees, as `git worktree repair` does.
if [ -f "${WORKTREE_DIR}/.git" ]; then
    COMMON_DIR="$(git -C "$MAIN_DIR" rev-parse --path-format=absolute --git-common-dir)"
    MOVED_FROM="$(sed -n 's/^gitdir: //p' "${WORKTREE_DIR}/.git" | head -1)"
    case "$MOVED_FROM" in
        /* | "") ;;
        *)
            if [ -d "${WORKTREE_DIR}/${MOVED_FROM}" ]; then
                MOVED_FROM="${WORKTREE_DIR}/${MOVED_FROM}"
            else
                MOVED_FROM="${COMMON_DIR}/worktrees/$(basename "$MOVED_FROM")"
            fi
            ;;
    esac
    OLD_PLACE=""
    if [ -f "${MOVED_FROM}/gitdir" ]; then
        OLD_PLACE="$(cat "${MOVED_FROM}/gitdir")"
        case "$OLD_PLACE" in
            /* | "") ;;
            *) OLD_PLACE="${MOVED_FROM}/${OLD_PLACE}" ;;
        esac
    fi
    if [ -n "$MOVED_FROM" ] && [ -d "$MOVED_FROM" ] \
        && [ "$(cd "${MOVED_FROM}/../.." && pwd -P)" = "$(cd "$COMMON_DIR" && pwd -P)" ] \
        && [ -n "$OLD_PLACE" ] && [ ! -e "$OLD_PLACE" ]; then
        MOVED_ON_BRANCH="no"
        if [ "$(cat "${MOVED_FROM}/HEAD" 2>/dev/null)" = "ref: refs/heads/${BRANCH}" ] || _sph_rebases_or_bisects_branch "$MOVED_FROM"; then
            MOVED_ON_BRANCH="yes"
        fi
        # Git manages no moved worktree that holds a submodule: the repair
        # relinks the worktree alone, and git then fails inside.
        MOVED_HARNESS="no"
        # One on a branch with no commit records nothing.
        if MOVED_HEAD="$(_sph_in "$MOVED_FROM" rev-parse --verify --quiet HEAD)"; then
            MOVED_HARNESS="$(_sph_records_submodule "$MAIN_DIR" "$MOVED_HEAD")" || exit 1
        fi
        if [ "$MOVED_HARNESS" = "yes" ] \
            || { [ "$MOVED_ON_BRANCH" = "no" ] && ! git -C "$WORKTREE_DIR" status --porcelain >/dev/null 2>&1; }; then
            OLD_PLACE="${OLD_PLACE%/.git}"
            MOVE_BACK="mv $(printf '%q' "$WORKTREE_DIR") $(printf '%q' "$OLD_PLACE")"
            # The directory that held it may be the one that was renamed.
            [ -d "$(dirname "$OLD_PLACE")" ] || MOVE_BACK="mkdir -p $(printf '%q' "$(dirname "$OLD_PLACE")") && ${MOVE_BACK}"
            {
                echo "Error: worktree ${WORKTREE_DIR} was moved here by hand, and git cannot manage it here: it holds a submodule (SPHarness/), or its paths are relative."
                echo "Nothing was changed. Move it back, and re-run the setup with the directory it was in:"
                echo "  ${MOVE_BACK}"
                if [ -e "$OLD_PLACE" ]; then
                    echo "${OLD_PLACE} exists again: look at what it holds and remove it first, or the worktree would be put inside it."
                fi
            } >&2
            exit 1
        fi
        if [ "$MOVED_ON_BRANCH" = "yes" ]; then
            echo "Worktree ${WORKTREE_DIR} was moved here by hand: repairing its registration..."
            git -C "$MAIN_DIR" worktree repair "$WORKTREE_DIR"
        fi
    fi
fi

# A worktree git lists on refs/heads/<branch> that lost its `.git` —
# its directory deleted by hand (no prune), or recreated since — makes
# `git worktree add` refuse the branch, here or in any other directory, as does
# one in the middle of a rebase or a bisect of this branch, listed on none; one listed in the
# directory given makes it refuse that directory, whatever it was on. Each
# such registration is removed, with its path exactly as the
# porcelain prints it, so the worktree is rebuilt in the directory given.
# A recreated directory goes first, when it holds nothing but `.DS_Store` and
# caches (`git worktree remove` refuses a directory without `.git`); one
# holding anything else stops the setup, as does an unreadable one. A locked registration is never touched: its volume
# may only be unmounted — `git worktree remove --force` refuses it, and so
# does the script before it empties a recreated directory. The awk reads the
# porcelain in paragraph mode, one block per worktree, matches a whole
# `branch` line (a branch X_17 never matches X_173) or `worktree` line, and prints `L <path>`
# for a locked one, `- <path>` otherwise.
_sph_unlock_hint() {
    {
        echo "Error: could not remove the registration of worktree $1."
        echo "If it is locked because its volume is not mounted, mount it and re-run the setup."
        echo "Otherwise unlock it, and the re-run will drop it and rebuild the worktree:"
        echo "  git worktree unlock $1"
    } >&2
    exit 1
}
REGISTRATIONS="$(git -C "$MAIN_DIR" rev-parse --path-format=absolute --git-common-dir)/worktrees"
# Where the worktree of the registration <1> is listed, by its `gitdir` file, which may be relative.
_sph_place() {
    local place rest=""
    place="$(cat "$1/gitdir")"
    case "$place" in
        /*) ;;
        # Resolved as far as it exists, as git does: the directories above it may be gone too.
        *)
            place="$1/${place%/.git}"
            while [ ! -d "$place" ]; do
                rest="/$(basename "$place")${rest}"
                place="$(dirname "$place")"
            done
            place="$(cd "$place" 2>/dev/null && pwd -P)${rest}"
            ;;
    esac
    echo "${place%/.git}"
}
# Whether git's directory <1> is the one of this repository's worktree in the directory given.
_sph_is_listed_here() {
    [ "$(dirname "$1")" -ef "$REGISTRATIONS" ] || return 1
    case "$(_sph_place "$1")" in
        "$WORKTREE_DIR" | "$WORKTREE_DIR_CANON") ;;
        *) return 1 ;;
    esac
}
# Git's directory of the worktree listed at <1>.
_sph_registration() {
    local registration
    for registration in "$REGISTRATIONS"/*; do
        [ -f "${registration}/gitdir" ] || continue
        [ "$(_sph_place "$registration")" != "$1" ] || echo "$registration"
    done
}
# Where the worktree in the middle of a rebase or a bisect of <branch> is listed.
_sph_unfinished_place() {
    local registration
    for registration in "$REGISTRATIONS"/*; do
        if _sph_rebases_or_bisects_branch "$registration"; then
            _sph_place "$registration"
            return
        fi
    done
}
BRANCH_WORKTREES="$(git -C "$MAIN_DIR" worktree list --porcelain | awk -v b="branch refs/heads/${BRANCH}" \
    -v given="worktree ${WORKTREE_DIR}" -v canon="worktree ${WORKTREE_DIR_CANON}" \
    -v unfinished="worktree $(_sph_unfinished_place)" '
    BEGIN { RS = ""; FS = "\n" }
    {
        hit = ($1 == given || $1 == canon || $1 == unfinished); locked = "-"
        for (i = 2; i <= NF; i++) {
            if ($i == b) hit = 1
            if ($i == "locked" || $i ~ /^locked /) locked = "L"
        }
        if (hit) { sub(/^worktree /, "", $1); print locked " " $1 }
    }')"
while IFS= read -r entry; do
    [ -n "$entry" ] || continue
    listed="${entry#? }"
    # An unreadable directory cannot tell whether it holds its `.git`.
    if [ -d "$listed" ] && ! { [ -r "$listed" ] && [ -x "$listed" ]; }; then
        {
            echo "Error: worktree ${listed} is listed by git but cannot be read."
            echo "Permission issue (possibly sudo-owned from a prior run). Resolve manually:"
            echo "  ls -la ${listed}"
            echo "  sudo chown -R \$(whoami) ${listed}   # if appropriate"
        } >&2
        exit 1
    fi
    [ -e "${listed}/.git" ] && continue
    # A locked one is refused below: its volume may only be unmounted.
    if [ "${entry%% *}" != "L" ]; then
        REGISTRATION="$(_sph_registration "$listed")"
        if [ -z "$REGISTRATION" ]; then
            {
                echo "Error: worktree ${listed} is listed by git but its .git is gone, and git's own directory of it was not found in ${REGISTRATIONS}: whether work would be lost with it could not be checked. Nothing was removed."
                echo "To drop it, with all that it holds, run this, then the setup again:"
                echo "  $(_sph_drop_command "$listed")"
            } >&2
            exit 1
        fi
        _sph_refuse_unpublished "$listed" "$REGISTRATION"
    fi
    if [ ! -e "$listed" ]; then
        echo "Worktree ${listed} is listed by git but its directory is gone."
    else
        echo "Worktree ${listed} is listed by git but its .git is gone."
        # Emptied below before the remove: a locked one is refused first.
        [ "${entry%% *}" = "L" ] && _sph_unlock_hint "$listed"
        if [ ! -d "$listed" ]; then
            CONTENT="(not a readable directory)"
        elif ! CONTENT="$(_sph_visible_content "$listed" strict)"; then
            echo "Error: could not list the content of ${listed}." >&2
            exit 1
        fi
        if [ -n "$CONTENT" ]; then
            {
                echo "Error: worktree ${listed} is listed by git but its .git is gone, and it holds:"
                echo "$CONTENT" | sed 's/^/  /'
                echo "Move these files out of ${listed}, remove the directory, and re-run the setup."
            } >&2
            exit 1
        fi
        rm -rf "$listed"
    fi
    echo "Removing its registration to recover..."
    git -C "$MAIN_DIR" worktree remove --force "$listed" || _sph_unlock_hint "$listed"
done <<EOF_WORKTREES
${BRANCH_WORKTREES}
EOF_WORKTREES

# Worktree directory present? Distinguish fully-set-up (idempotent no-op)
# from partially-set-up (recover by removing and continuing). The previous
# unconditional `exit 1` here was a partial-state trap: any failure later
# in the script (e.g. a non-fast-forward `push -u`, network blip, or
# missing remote) left the worktree directory on disk and blocked all
# subsequent retries.
if [ -d "$WORKTREE_DIR" ]; then
    # Treat as fully set up only if git agrees this is a tracked worktree
    # whose HEAD is on $BRANCH AND whose upstream is origin/$BRANCH.
    # `grep -qxF` requires a full-line match (porcelain emits one entry per
    # line with the exact path) so a sibling prefix collision — e.g.
    # checking <prefix>_17 while <prefix>_173 also exists — cannot false-positive.
    IS_TRACKED_WORKTREE="no"
    # Accept either the verbatim or canonical form: `git worktree add`'s
    # recorded path may match either, depending on git version and
    # platform symlink layout (macOS /var → /private/var). Multiple `-e`
    # patterns to `grep -F` are portable on macOS bash 3.2 and Linux.
    if git -C "$MAIN_DIR" worktree list --porcelain \
        | grep -E "^worktree " \
        | sed 's/^worktree //' \
        | grep -qxF -e "$WORKTREE_DIR" -e "$WORKTREE_DIR_CANON"; then
        IS_TRACKED_WORKTREE="yes"
    fi
    # Once the worktree listed there was deleted, another repository may have taken its place: a
    # clone, or the worktree of another project that shares the directory. A git that cannot
    # be read is said below.
    OWN_GIT=""
    [ ! -e "${WORKTREE_DIR}/.git" ] || OWN_GIT="$(git -C "$WORKTREE_DIR" rev-parse --absolute-git-dir 2>/dev/null || true)"
    if [ -n "$OWN_GIT" ] && ! _sph_is_listed_here "$OWN_GIT"; then
        IS_TRACKED_WORKTREE="no"
    fi
    # The cleanliness gate must run only on the destructive
    # arms, NOT before the happy-path no-op detection. A developer with
    # uncommitted edits in a healthy <prefix>_<N> worktree re-running setup
    # (re-symlink, re-verify upstream) was previously blocked by the
    # cleanliness check before reaching the "already set up" early-return.
    # Resolve happy path / detached-HEAD first; only then gate destructive
    # recovery on cleanliness.
    if [ "$IS_TRACKED_WORKTREE" = "yes" ]; then
        # Previously `|| echo ""` silently swallowed
        # rev-parse failure, which `git status` below catches in *most*
        # cases — but not when `.git` is a *file* with a bad gitdir
        # pointer (rev-parse fails first, status path never runs because
        # its `.git` guard sees `.git` as present). Capture stderr
        # and surface it; the operator gets a real remediation hint.
        RP_STDERR="$(mktemp -t worktree-setup.XXXXXX)"
        TMPFILES+=("$RP_STDERR")
        if ! ACTUAL_HEAD="$(git -C "$WORKTREE_DIR" rev-parse --abbrev-ref HEAD 2>"$RP_STDERR")"; then
            {
                echo "Error: 'git rev-parse --abbrev-ref HEAD' failed in ${WORKTREE_DIR}."
                echo "  Stderr: $(cat "$RP_STDERR")"
                echo "The worktree's git metadata may be corrupted or the main checkout's"
                echo "worktree entry for it may have been removed. Resolve manually:"
                echo "  cd ${WORKTREE_DIR} && cat .git   # inspect gitdir pointer"
                echo "  ls -la ${MAIN_DIR}/.git/worktrees/"
            } >&2
            exit 1
        fi
        # `rev-parse --abbrev-ref HEAD` returns the literal string 'HEAD'
        # in detached state — the equality check below would silently
        # fail and fall through to destructive recovery, but detached
        # HEAD is often intentional inspection. Refuse and ask the
        # operator to resolve.
        if [ "$ACTUAL_HEAD" = "HEAD" ]; then
            IN_WORKTREE="cd $(printf '%q' "$WORKTREE_DIR") &&"
            IN_PROGRESS="$(_sph_in_progress "$OWN_GIT")"
            {
                echo "Error: worktree ${WORKTREE_DIR} is in detached-HEAD state."
                echo "Refusing to recover automatically — this may be intentional inspection."
                # The commits of a rebase are its own: what becomes of them is said below.
                [ "$IN_PROGRESS" = "rebase" ] || _sph_say_kept_alone "$OWN_GIT" "$WORKTREE_DIR"
                if [ -n "$IN_PROGRESS" ]; then
                    # Git refuses the checkout, or leaves this open after it.
                    echo "A git ${IN_PROGRESS} is in progress there. Finish it, once its conflicts are resolved:"
                    echo "  ${IN_WORKTREE} git ${IN_PROGRESS} --continue"
                    echo "Or leave it, which drops all that was done and committed there since it began:"
                    echo "  ${IN_WORKTREE} git ${IN_PROGRESS} --abort"
                elif [ -f "${OWN_GIT}/BISECT_LOG" ]; then
                    echo "It is in the middle of a bisect. Leave it, for the branch of the task:"
                    echo "  ${IN_WORKTREE} git bisect reset ${BRANCH}"
                else
                    echo "Go back to the branch of the task:"
                    echo "  ${IN_WORKTREE} git checkout ${BRANCH}"
                fi
                echo "…then re-run this script."
            } >&2
            exit 1
        fi
        ACTUAL_UPSTREAM="$(git -C "$WORKTREE_DIR" rev-parse --abbrev-ref --symbolic-full-name '@{u}' 2>/dev/null || echo "")"
        if [ "$ACTUAL_HEAD" = "$BRANCH" ] && [ "$ACTUAL_UPSTREAM" = "origin/${BRANCH}" ]; then
            # In git's directory of this worktree, while a move forward is not finished: a
            # setup killed there leaves the files at origin's tip, their submodules behind.
            MOVE_UNFINISHED="$(git -C "$WORKTREE_DIR" rev-parse --path-format=absolute --git-path sph-move-unfinished)"
            if [ -e "$MOVE_UNFINISHED" ]; then
                _sph_finish_move
            else
                _sph_refill_harness
            fi
            _sph_compare_with_origin
            _sph_refuse_both_sides
            [ "$ORIGIN_ONLY" -eq 0 ] || _sph_move_forward
            # setup_task.py (_worktree_kept) reads this line: keep its wording in step.
            echo "Worktree ${WORKTREE_DIR} already set up on ${BRANCH} tracking origin/${BRANCH}."
            exit 0
        fi
    fi
    # Refuse to proceed when $WORKTREE_DIR is unreadable.
    # Otherwise `find` emits nothing, HAS_NONGIT_CONTENT stays empty, and
    # recovery falls through to `rm -rf` which then fails messily.
    if ! { [ -r "$WORKTREE_DIR" ] && [ -x "$WORKTREE_DIR" ]; }; then
        {
            echo "Error: ${WORKTREE_DIR} exists but is not readable/executable."
            echo "Permission issue (possibly sudo-owned from a prior run). Resolve manually:"
            echo "  ls -la ${WORKTREE_DIR}"
            echo "  sudo chown -R \$(whoami) ${WORKTREE_DIR}   # if appropriate"
        } >&2
        exit 1
    fi
    # Refuse to silently destroy uncommitted work or stray
    # user-created files. Both destructive recovery arms below
    # (`worktree remove --force` and `rm -rf`) drop content without
    # warning — guard with an explicit cleanliness check before touching
    # disk. The check has to cope with both a real tracked worktree
    # (`.git` present, `git status` works) and an
    # untracked stale directory (may have no `.git`, may just contain
    # user-created files). The stashes have no say: the list is the
    # repository's, and the removal of a worktree removes none.
    DIRTY=""
    HAS_NONGIT_CONTENT=""
    if [ -d "${WORKTREE_DIR}/.git" ] || [ -f "${WORKTREE_DIR}/.git" ]; then
        # `if ! ...` rather than `2>/dev/null || true`: a real `git
        # status` failure (corrupt index, broken .git file) must surface
        # — not be swallowed and mistaken for "clean".
        if ! DIRTY="$(git -C "$WORKTREE_DIR" status --porcelain)"; then
            if _sph_is_no_worktree "$WORKTREE_DIR"; then
                {
                    echo "Error: ${WORKTREE_DIR} has a git of its own, which is not the one of a worktree that git lists there, and 'git status' fails in it: git says why above. The work that it holds could not be checked. Nothing was removed."
                    _sph_say_how_to_remove "$WORKTREE_DIR"
                } >&2
                exit 1
            fi
            {
                echo "Error: 'git status' failed in ${WORKTREE_DIR}."
                echo "The worktree's git metadata may be corrupted. Resolve manually:"
                echo "  cd ${WORKTREE_DIR} && git status   # inspect error"
            } >&2
            exit 1
        fi
        _sph_refuse_unpublished "$WORKTREE_DIR" "$OWN_GIT"
    fi
    if [ -d "$WORKTREE_DIR" ]; then
        OFFENDING="$(_sph_visible_content "$WORKTREE_DIR")"
        if [ -n "$OFFENDING" ]; then
            HAS_NONGIT_CONTENT="$OFFENDING"
        fi
    fi
    # When the worktree is tracked by porcelain but `.git`
    # has been manually removed, DIRTY is empty (the
    # `.git`-present guard above short-circuits) and the prior
    # HAS_NONGIT_CONTENT clause was gated on `IS_TRACKED_WORKTREE="no"`.
    # Recovery would then `worktree remove --force` and wipe user
    # content. Gate destructive recovery on HAS_NONGIT_CONTENT whenever
    # `.git` is absent, regardless of tracked-status — DIRTY is
    # unknowable in that state so it can't speak for cleanliness.
    NO_GIT_PRESENT="no"
    if [ ! -d "${WORKTREE_DIR}/.git" ] && [ ! -f "${WORKTREE_DIR}/.git" ]; then
        NO_GIT_PRESENT="yes"
    fi
    if [ -n "$DIRTY" ] || \
       { [ "$NO_GIT_PRESENT" = "yes" ] && [ -n "$HAS_NONGIT_CONTENT" ]; }; then
        {
            echo "Error: ${WORKTREE_DIR} has uncommitted changes or non-git content."
            echo "  Status:  ${DIRTY:-(none)}"
            echo "  Other:   ${HAS_NONGIT_CONTENT:-(none)}"
            echo "Refusing to destructively recover. Resolve manually:"
            echo "  ls -la ${WORKTREE_DIR}"
        } >&2
        exit 1
    fi
    # Before the recovery lines below, which setup_task.py reads as a rebuild.
    if _sph_is_no_worktree "$WORKTREE_DIR"; then
        {
            echo "Error: ${WORKTREE_DIR} has a git of its own, which is not the one of a worktree that git lists there: a repository cloned by hand, a worktree copied or moved by hand, or another project's. Nothing was removed."
            _sph_say_how_to_remove "$WORKTREE_DIR"
        } >&2
        exit 1
    fi
    if [ "$IS_TRACKED_WORKTREE" = "yes" ]; then
        echo "Worktree ${WORKTREE_DIR} exists but is in a partial state"
        echo "  (HEAD='${ACTUAL_HEAD}', upstream='${ACTUAL_UPSTREAM}')."
        # setup_task.py (_worktree_rebuilt) reads this line: keep its wording in step.
        echo "Removing tracked worktree to recover..."
        # Surface a clear remediation message if `worktree remove --force`
        # fails (locked worktree, corrupted .git file, permission). Without
        # this, `set -e` aborts with no actionable hint.
        if ! git -C "$MAIN_DIR" worktree remove --force "$WORKTREE_DIR"; then
            # setup_task.py (_worktree_rebuilt) reads this line: keep its wording in step.
            {
                echo "Error: 'git worktree remove --force' failed on ${WORKTREE_DIR}."
                echo "The worktree may be locked. Try:"
                echo "  git worktree unlock ${WORKTREE_DIR}"
                echo "  git worktree remove --force ${WORKTREE_DIR}"
                echo "…then re-run this script."
            } >&2
            exit 1
        fi
    else
        echo "Directory ${WORKTREE_DIR} exists but is not a tracked git worktree."
        # setup_task.py (_worktree_rebuilt) reads this line: keep its wording in step.
        echo "Removing stale directory to recover..."
        rm -rf "$WORKTREE_DIR"
    fi
fi

# The local branch at its start before the worktree exists: its files are then filled
# once. Origin's tip when the branch is missing or behind; origin/<base> when origin does
# not have it and origin/<base> has all its commits, as a finished task leaves it. With
# commits on both sides, it is left as it is, and refused before the push, in the worktree
# where they can be brought together.
_sph_compare_with_origin
START=""
if ! LOCAL_TIP="$(git -C "$MAIN_DIR" rev-parse --verify --quiet "refs/heads/${BRANCH}")"; then
    START="$ORIGIN_TIP"
elif [ -n "$ORIGIN_TIP" ]; then
    [ "$ORIGIN_ONLY" -eq 0 ] || [ "$LOCAL_ONLY" -gt 0 ] || START="$ORIGIN_TIP"
elif git -C "$MAIN_DIR" merge-base --is-ancestor "$LOCAL_TIP" "origin/${BASE}"; then
    START="$(git -C "$MAIN_DIR" rev-parse "origin/${BASE}")"
    [ "$START" != "$LOCAL_TIP" ] || START=""
fi
if [ -n "$START" ]; then
    if ! git -C "$MAIN_DIR" branch --force --no-track "$BRANCH" "$START" >&2; then
        echo "Error: could not bring the local ${BRANCH} to ${START}: fix what git says above, then run the setup again" >&2
        exit 1
    fi
    if [ -z "$ORIGIN_TIP" ]; then
        _sph_say_from_origin "restarted from ${BASE}, which has all its commits, at $(_sph_short "$START")"
    elif [ -z "$LOCAL_TIP" ]; then
        _sph_say_from_origin "taken with its $(_sph_commits "origin/${BASE}..${START}") past ${BASE}, to $(_sph_short "$START")"
    else
        _sph_say_moved_forward "$LOCAL_TIP" "$START"
    fi
fi

# Create worktrees parent directory if needed
mkdir -p "$WORKTREES_DIR"

# Create worktree — reuse existing branch or create new one
if git -C "$MAIN_DIR" show-ref --verify --quiet "refs/heads/${BRANCH}" 2>/dev/null; then
    echo "Creating worktree at ${WORKTREE_DIR} using existing branch ${BRANCH}..."
    git -C "$MAIN_DIR" worktree add "$WORKTREE_DIR" "$BRANCH"
else
    echo "Creating worktree at ${WORKTREE_DIR} on new branch ${BRANCH}..."
    git -C "$MAIN_DIR" worktree add "$WORKTREE_DIR" -b "$BRANCH" "origin/${BASE}"
fi

if ! HARNESS_RECORDED="$(_sph_records_submodule "$WORKTREE_DIR")"; then
    _sph_drop_worktree
    exit 1
fi
[ "$HARNESS_RECORDED" = "no" ] || _sph_fill_harness

# One harness environment per repository, the main checkout's
# .sph/venv; a new or rebuilt worktree gets a link to it, before the project's
# brick. setup_task.py builds it before it calls this script.
if ! "$PYTHON" "${SCRIPTS}/harness_env.py" --link "$WORKTREE_DIR" >&2; then
    _sph_drop_worktree
    echo "Error: the harness's environment could not be linked in ${WORKTREE_DIR} (${PYTHON} ${SCRIPTS}/harness_env.py --link): fix what is said above, then run the setup again" >&2
    exit 1
fi

# The project's own brick, when the main checkout has one. It runs
# once, in the worktree, on a new or rebuilt worktree only (the early return
# above keeps one already set up), before the HEAD check and the push. Its
# output goes to stderr, which setup_task.py shows on a failure, and keeps the
# lines it parses on stdout. A failure removes the worktree this run created,
# whatever the brick left in it, and keeps its branch: the
# early return would keep a worktree whose branch already tracks
# origin/<branch>, and the cleanliness check would refuse one holding a file
# the brick wrote; the next setup creates it again and runs the brick again.
BRICK="${MAIN_DIR}/scripts/project/worktree.sh"
if [ -e "$BRICK" ] || [ -L "$BRICK" ]; then
    echo "Running the project's worktree step: ${BRICK}"
    set +e
    (cd "$WORKTREE_DIR" && bash "$BRICK" "$MAIN_DIR" "$WORKTREE_DIR") 1>&2
    BRICK_RC=$?
    set -e
    if [ "$BRICK_RC" -ne 0 ]; then
        _sph_drop_worktree
        echo "Error: the project's worktree step failed (exit ${BRICK_RC}): ${BRICK}" >&2
        exit 1
    fi
fi

# Verify the worktree's HEAD landed on the expected branch. A downstream
# session (e.g. Claude Desktop auto-isolation) that creates its own
# worktree on top of this one inherits HEAD — if HEAD is wrong here, the
# user ends up needing to "change the branch" manually after opening.
ACTUAL_BRANCH="$(git -C "$WORKTREE_DIR" rev-parse --abbrev-ref HEAD)"
if [ "$ACTUAL_BRANCH" != "$BRANCH" ]; then
    {
        echo "Error: worktree HEAD is on '${ACTUAL_BRANCH}', expected '${BRANCH}'"
        echo "Attempting recovery with explicit checkout..."
    } >&2
    if ! git -C "$WORKTREE_DIR" checkout "$BRANCH"; then
        echo "Recovery failed. Worktree at ${WORKTREE_DIR} is in an inconsistent state." >&2
        exit 1
    fi
    ACTUAL_BRANCH="$(git -C "$WORKTREE_DIR" rev-parse --abbrev-ref HEAD)"
    if [ "$ACTUAL_BRANCH" != "$BRANCH" ]; then
        echo "Recovery still failed. HEAD is on '${ACTUAL_BRANCH}'." >&2
        exit 1
    fi
fi

# Commits on both sides: the push would be refused.
_sph_refuse_both_sides

# Publish the branch to origin and set upstream → origin/${BRANCH}.
# This makes `git push` / `git pull` Just Work without flags and guarantees
# the upstream is the feature branch, never origin/<base> (regardless of
# git's branch.autoSetupMerge default). Idempotent: if origin/${BRANCH}
# already exists and matches the local tip, push is a no-op but still
# (re)sets the upstream — repairing any pre-existing branch that was
# created with the old buggy origin/<base> upstream.
# Positioned AFTER the HEAD verification block so we never publish content
# from an unexpected HEAD to origin/${BRANCH}.
echo "Publishing ${BRANCH} to origin and setting upstream..."
# Wrap the push with explicit failure handling: under bare `set -e` the
# script aborts with no actionable hint on auth expiry, network drop,
# pre-push hook reject, or credential prompt hang.
# The previous wording said "Worktree IS fully set up locally
# — only the publish step failed", which misled operators into thinking
# a re-run would skip straight past setup. In fact the partial-state
# recovery arm rebuilds the worktree from scratch on the next run.
# Point at the manual retry as the primary remediation; note re-running
# as a slower-but-safe alternative.
if ! git -C "$WORKTREE_DIR" push -u origin "${BRANCH}"; then
    {
        echo "Error: 'git push -u origin ${BRANCH}' failed."
        echo "Common causes: auth expired, network drop, pre-push hook reject."
        echo "The worktree is built locally and the failure is just in the"
        echo "publish step. The simplest fix is to retry the push directly:"
        echo "  cd ${WORKTREE_DIR} && git push -u origin ${BRANCH}"
        echo "Re-running this script would rebuild the worktree from scratch"
        echo "(slower, but harmless if you prefer that)."
    } >&2
    exit 1
fi

echo ""
echo "Worktree ready: ${WORKTREE_DIR}"
echo "Branch: ${BRANCH} (HEAD verified)"
echo "To start working: cd ${WORKTREE_DIR}"
