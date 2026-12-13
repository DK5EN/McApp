#!/bin/bash
# release_tags.sh - tag handling for release.sh (sourced, never run directly).
#
# Needs from the caller: PROJECT_DIR, WEBAPP_DIR, log_info, log_warn,
# read_pyproject_version and the _CLEANUP_TAG variable.
#
# The remote tag cleanup is limited to repos THIS run pushed the tag to
# (_PUSHED_TAG_REPOS). A tag that was already on the remote (cut by the daily
# dev-release workflow, or by another clone) is never ours to delete.

_PUSHED_TAG_REPOS=()      # repo dirs whose remote received our tag push

# Push the tag; remember the repo only when the tag was absent from the remote
# before (an identical foreign tag makes the push a silent no-op, not ours).
_push_tag() {
  local repo_dir="$1" version="$2" existed=false
  if git -C "$repo_dir" ls-remote --tags origin "refs/tags/${version}" | grep -q .; then
    existed=true
  fi
  git -C "$repo_dir" push origin "$version" || return 1
  [[ "$existed" == true ]] || _PUSHED_TAG_REPOS+=("$repo_dir")
}

_tag_was_pushed_to() {
  local repo_dir="$1" pushed
  for pushed in ${_PUSHED_TAG_REPOS[@]+"${_PUSHED_TAG_REPOS[@]}"}; do
    [[ "$pushed" == "$repo_dir" ]] && return 0
  done
  return 1
}

# Failure path: drop the local tag, and the remote tag only where we pushed it.
cleanup_release_tags() {
  [[ -n "$_CLEANUP_TAG" ]] || return 0
  local repo_dir repo_name
  for repo_dir in "$PROJECT_DIR" "$WEBAPP_DIR"; do
    repo_name=$(basename "$repo_dir")
    if git -C "$repo_dir" tag -l "$_CLEANUP_TAG" | grep -q .; then
      git -C "$repo_dir" tag -d "$_CLEANUP_TAG" &>/dev/null
      log_warn "  Deleted local tag ${_CLEANUP_TAG} in ${repo_name}"
    fi
    if _tag_was_pushed_to "$repo_dir" \
      && git -C "$repo_dir" ls-remote --tags origin "refs/tags/${_CLEANUP_TAG}" | grep -q .; then
      git -C "$repo_dir" push origin --delete "$_CLEANUP_TAG" &>/dev/null 2>&1 || true
      log_warn "  Deleted remote tag ${_CLEANUP_TAG} in ${repo_name}"
    fi
  done
}

# Dev: find the next -dev.N tag for the current version. Remote tags count too,
# so a clone that missed the daily cut does not pick a tag that already exists.
get_next_dev_tag() {
  local current
  current=$(read_pyproject_version)
  local prefix="v${current}-dev"

  git -C "$PROJECT_DIR" fetch --tags --quiet origin 2>/dev/null \
    || log_warn "Could not fetch tags from origin; falling back to ls-remote"

  local highest=0 tag
  while IFS= read -r tag; do
    [[ -z "$tag" ]] && continue
    local num="${tag##*.}"
    if [[ "$num" =~ ^[0-9]+$ ]] && (( num > highest )); then
      highest=$num
    fi
  done < <({
    git -C "$PROJECT_DIR" tag -l "${prefix}.*"
    git -C "$PROJECT_DIR" ls-remote --tags origin "refs/tags/${prefix}.*" 2>/dev/null \
      | sed 's|.*refs/tags/||; s|\^{}$||'
  })

  echo "${prefix}.$((highest + 1))"
}

tag_both_repos() {
  local version="$1"
  local annotated="${2:-false}"

  log_info "Tagging ${version} in both repos..."

  for repo_dir in "$PROJECT_DIR" "$WEBAPP_DIR"; do
    local repo_name
    repo_name=$(basename "$repo_dir")

    if [[ "$annotated" == true ]]; then
      git -C "$repo_dir" tag -a "$version" -m "Release ${version}"
    else
      git -C "$repo_dir" tag "$version"
    fi

    log_info "  ${repo_name}: tagged ${version}"
  done

  _CLEANUP_TAG="$version"
}

# Dev: push the tag only (no branch merge involved).
# Must run BEFORE `gh release create` — see upload_dev.
push_tags_both_repos() {
  local version="$1"

  log_info "Pushing tags in both repos..."

  for repo_dir in "$PROJECT_DIR" "$WEBAPP_DIR"; do
    local repo_name
    repo_name=$(basename "$repo_dir")

    _push_tag "$repo_dir" "$version"

    log_info "  ${repo_name}: pushed ${version}"
  done
}

push_main_and_tags() {
  local version="$1"

  log_info "Pushing main + tags in both repos..."

  for repo_dir in "$PROJECT_DIR" "$WEBAPP_DIR"; do
    local repo_name
    repo_name=$(basename "$repo_dir")

    git -C "$repo_dir" push origin main
    _push_tag "$repo_dir" "$version"

    log_info "  ${repo_name}: pushed main + ${version}"
  done
}
