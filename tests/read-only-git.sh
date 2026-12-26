#!/bin/sh
# Only the installed CLI runs behind this guard. Fixture construction uses Git directly.
allowed_git_read() {
    case "$0" in */git) ;; *) return 1 ;; esac
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --no-optional-locks|--literal-pathspecs) shift ;;
            -c) [ "$2" = core.fsmonitor=false ] || return 1; shift 2 ;;
            -C) [ "$#" -ge 2 ] || return 1; shift 2 ;;
            *) break ;;
        esac
    done
    case "$1" in
        rev-parse|for-each-ref|rev-list|log|status|ls-files|check-ignore) return 0 ;;
        worktree) [ "$2" = list ] ;;
        reflog) [ "$2" = show ] ;;
        remote) [ "$#" = 1 ] || [ "$2" = get-url ] ;;
        config) [ "$2" = --get ] ;;
        symbolic-ref)
            case "$*" in
                "symbolic-ref HEAD"|"symbolic-ref refs/remotes/origin/HEAD"|"symbolic-ref --quiet --short HEAD") return 0 ;;
                *) return 1 ;;
            esac ;;
        ls-remote) [ "$LIVE" = yes ] && [ "$GIT_ALLOW_PROTOCOL" = file ] ;;
        *) return 1 ;;
    esac
}

if allowed_git_read "$@"; then
    exec "$REAL_GIT" "$@"
fi
echo "$0 $*" >> "$BLOCKED"
exit 99
