# Web Runtime Security

## Release #220 remediation

Release #220 reported 39 HIGH/CRITICAL vulnerability findings
across 15 runtime packages.

The remediation updates the immutable Nginx base image to:

`nginx:stable-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce`

The candidate uses Alpine 3.24.4 and Nginx 1.30.9.

## Targeted package updates

Dockerfile.web downloads three official Alpine v3.24 x86_64
packages:

- busybox 1.37.0-r35
- busybox-binsh 1.37.0-r35
- ssl_client 1.37.0-r35

Each package is verified against its pinned SHA-256 checksum
before installation.

Packages are installed together using normal Alpine signature
and dependency validation with --no-cache and --no-network.

No signature bypass, general package upgrade, or vulnerability
suppression is permitted.

## Required runtime package versions

| Package | Required version |
|---|---|
| libuuid | 2.42.3-r1 |
| libexpat | 2.11.0-r0 |
| pcre2 | 10.49-r0 |
| tiff | 4.7.2-r0 |
| busybox | 1.37.0-r35 |
| busybox-binsh | 1.37.0-r35 |
| ssl_client | 1.37.0-r35 |
| nginx | 1.30.9-r1 |

The hosted build inspects the actual runtime image without
network access or filesystem writes before emitting successful
build outputs.

## Local validation evidence

- CI regression tests: 94 passed.
- Focused Web security tests: 25 passed, included in CI.
- Preparation tests: 87 passed, 1 privileged test skipped.
- Build script syntax validation: passed.

These tests do not substitute for an actual container build
and vulnerability scan.

## Mandatory hosted validation

The release workflow must build and inspect the actual Web
image and enforce the existing Trivy security policy:

- Scanners: vuln,secret
- Severity: HIGH,CRITICAL
- ignore-unfixed=false
- exit-code=1

All HIGH/CRITICAL findings must block release progression.
Only sanitized diagnostics may be retained on failure.
Raw secret findings must not be uploaded.

Private-user attestation remains unavailable where unsupported.
The release manifest requires API, Worker, Web, validation,
and migrations to succeed.

The actual patched-image build and security scan remain pending.
No successful scan or derived image digest is claimed.

## Deployment restrictions

Non-root execution, Firebase environment isolation, existing
Web security configuration and Pilot indexing rules remain
unchanged.

This remediation does not authorize image publication,
Pilot deployment or Production deployment.

If pinned packages become unavailable or fail checksum or
signature verification, stop and review the security baseline.
Never fall back to an unpinned installation or suppress findings.
