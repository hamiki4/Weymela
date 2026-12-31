#!/usr/bin/env bash
set -euo pipefail
test "${GITHUB_ACTIONS:-}" = true || { printf '%s\n' 'Image builds are restricted to CI/external builders.' >&2; exit 1; }
component="${1:?api, worker or web required}"
case "$component" in api|worker|web) ;; *) exit 1;; esac
if test "${GITHUB_REF:-}" != refs/heads/main; then
  [[ "${GITHUB_EVENT_NAME:-}" = workflow_dispatch && "${GITHUB_REF:-}" = refs/heads/release/* && "${V3_FIREBASE_TARGET:-pilot}" = pilot ]] || {
    printf '%s\n' 'Only an explicitly dispatched Pilot release candidate may build outside main.' >&2; exit 1;
  }
fi
test "${GITHUB_SHA:-}" = "$(git rev-parse HEAD)"
owner="$(printf '%s' "$GITHUB_REPOSITORY_OWNER" | tr '[:upper:]' '[:lower:]')"
release="v3-${GITHUB_SHA}-run${GITHUB_RUN_ID}-attempt${GITHUB_RUN_ATTEMPT}"
image="ghcr.io/$owner/weymela-v3-$component:$release"
mkdir -p .artifacts/release
if docker buildx imagetools inspect "$image" >/dev/null 2>&1; then
  printf '%s\n' 'Refusing to overwrite an existing release tag.' >&2; exit 1
fi
resolve_base() {
  local reference="$1" digest
  digest="$(docker buildx imagetools inspect "$reference" --format '{{json .Manifest}}' | python3 -c 'import json,sys; print(json.load(sys.stdin)["digest"])')"
  [[ "$digest" =~ ^sha256:[a-f0-9]{64}$ ]] || exit 1
  printf '%s@%s' "$reference" "$digest"
}
if test "$component" = web; then
  : "${VITE_FIREBASE_API_KEY:?Firebase Web API key is required for the selected target}"
  : "${VITE_FIREBASE_AUTH_DOMAIN:?Firebase Web auth domain is required for the selected target}"
  : "${VITE_FIREBASE_PROJECT_ID:?Firebase Web project is required for the selected target}"
  : "${VITE_FIREBASE_APP_ID:?Firebase Web app ID is required for the selected target}"
  firebase_target="${V3_FIREBASE_TARGET:-pilot}"
  case "$firebase_target" in
    pilot) test "$VITE_FIREBASE_PROJECT_ID" = weymela-pilot ;;
    production) test "$VITE_FIREBASE_PROJECT_ID" = weymela-production ;;
    *) printf '%s\n' 'Only the Pilot or Production Firebase target is supported.' >&2; exit 1 ;;
  esac
  [[ "$VITE_FIREBASE_API_KEY" =~ ^AIza[A-Za-z0-9_-]{35}$ ]]
  [[ "$VITE_FIREBASE_AUTH_DOMAIN" =~ ^[a-z0-9]([a-z0-9.-]{0,251}[a-z0-9])?$ ]]
  [[ "$VITE_FIREBASE_APP_ID" =~ ^[0-9]+:[0-9]+:web:[A-Za-z0-9]+$ ]]
  node_image="$(resolve_base node:24-bookworm-slim)"
  frontend_source_fingerprint="$({
    git ls-files -z -- src/Weymela.Web
  } | python3 -c '
import hashlib
import pathlib
import sys

paths = sorted(path for path in sys.stdin.buffer.read().split(b"\0") if path)
if not paths:
    raise SystemExit("No tracked Web frontend inputs found")
digest = hashlib.sha256()
for name in paths:
    data = pathlib.Path(name.decode("utf-8")).read_bytes()
    digest.update(len(name).to_bytes(8, "big"))
    digest.update(name)
    digest.update(len(data).to_bytes(8, "big"))
    digest.update(data)
print(digest.hexdigest())
')"
  [[ "$frontend_source_fingerprint" =~ ^[a-f0-9]{64}$ ]]
  # The pinned upstream includes the previous libuuid, libexpat, pcre2 and TIFF fixes.
  # Dockerfile.web applies checksum-pinned, offline BusyBox security updates.
  # Runtime package checks and mandatory Trivy scanning remain enforced.
  web_image="nginx:stable-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce"
  build_args=(--build-arg "NODE_IMAGE=$node_image" --build-arg "WEB_IMAGE=$web_image"
    --build-arg "V3_SOURCE_COMMIT=$GITHUB_SHA"
    --build-arg "V3_FRONTEND_SOURCE_FINGERPRINT=$frontend_source_fingerprint"
    --build-arg "V3_FIREBASE_TARGET=$firebase_target"
    --build-arg "VITE_FIREBASE_API_KEY=$VITE_FIREBASE_API_KEY"
    --build-arg "VITE_FIREBASE_AUTH_DOMAIN=$VITE_FIREBASE_AUTH_DOMAIN"
    --build-arg "VITE_FIREBASE_PROJECT_ID=$VITE_FIREBASE_PROJECT_ID"
    --build-arg "VITE_FIREBASE_APP_ID=$VITE_FIREBASE_APP_ID")
  printf '%s\n%s\n' "$node_image" "$web_image" > ".artifacts/release/$component-bases.txt"
  printf '%s\n' "$VITE_FIREBASE_PROJECT_ID" > ".artifacts/release/web-firebase-project.txt"
  printf '%s\n' "$firebase_target" > ".artifacts/release/web-firebase-target.txt"
else
  sdk_image="$(resolve_base mcr.microsoft.com/dotnet/sdk:10.0-noble)"
  runtime_image="$(resolve_base mcr.microsoft.com/dotnet/aspnet:10.0-noble)"
  build_args=(--build-arg "SDK_IMAGE=$sdk_image" --build-arg "RUNTIME_IMAGE=$runtime_image")
  printf '%s\n%s\n' "$sdk_image" "$runtime_image" > ".artifacts/release/$component-bases.txt"
fi
docker buildx build --platform linux/amd64 --load --provenance=false \
  --file "docker/Dockerfile.$component" --tag "$image" \
  --label "org.opencontainers.image.source=https://github.com/$GITHUB_REPOSITORY" \
  --label "org.opencontainers.image.revision=$GITHUB_SHA" \
  --label "org.opencontainers.image.version=$release" "${build_args[@]}" .
if test "$component" = web; then
  expected_build_identity="$(printf '{\"commit\":\"%s\",\"frontendSourceFingerprint\":\"%s\"}' \
    "$GITHUB_SHA" "$frontend_source_fingerprint")"
  docker run --rm --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --env "EXPECTED_BUILD_IDENTITY=$expected_build_identity" \
    --entrypoint /bin/sh "$image" -c \
    'test "$(cat /usr/share/nginx/html/build-identity.json)" = "$EXPECTED_BUILD_IDENTITY"'
  # Check the actual built runtime on the hosted builder, before Trivy/publish.
  docker run --rm --network none --read-only --cap-drop ALL \
    --security-opt no-new-privileges --entrypoint /sbin/apk "$image" info -v \
    > .artifacts/release/web-runtime-packages.txt
  grep -Fx 'libuuid-2.42.3-r1' .artifacts/release/web-runtime-packages.txt
  grep -Fx 'libexpat-2.11.0-r0' .artifacts/release/web-runtime-packages.txt
  grep -Fx 'tiff-4.7.2-r0' .artifacts/release/web-runtime-packages.txt
  grep -Fx 'pcre2-10.49-r0' .artifacts/release/web-runtime-packages.txt
  grep -Fx 'busybox-1.37.0-r35' .artifacts/release/web-runtime-packages.txt
  grep -Fx 'busybox-binsh-1.37.0-r35' .artifacts/release/web-runtime-packages.txt
  grep -Fx 'ssl_client-1.37.0-r35' .artifacts/release/web-runtime-packages.txt
  grep -Fx 'nginx-1.30.9-r1' .artifacts/release/web-runtime-packages.txt
fi
printf 'image=%s\nrelease=%s\n' "$image" "$release" >> "$GITHUB_OUTPUT"
