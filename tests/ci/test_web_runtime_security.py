"""Web package-pin regressions. Execute real shell guards with inert tools, not images."""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import textwrap
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[2]
DOCKERFILE = (ROOT / 'docker/Dockerfile.web').read_text()
BUILD = ROOT / 'tools/ci/build-image.sh'
BASE = 'nginx:stable-alpine@sha256:83cc137be6094da4a311e2882a048eb15d463ff06250f4c05dd611d27468bdce'
APK_SHA256 = '8306e5bb577696c9069fe1dfd9e1dcc39d2d481c6a1b0e707fd03c3e21aa6aa2'
APK_URL = 'https://dl-cdn.alpinelinux.org/alpine/v3.24/main/x86_64/libuuid-2.42.3-r1.apk'
LIBEXPAT_SHA256 = '3779d8b0dfac33f82fd4ca0749318066e6beabe77cd788aa2d9f502e74a87b07'
LIBEXPAT_URL = 'https://dl-cdn.alpinelinux.org/alpine/v3.24/main/x86_64/libexpat-2.11.0-r0.apk'
PCRE2_SHA256 = '2919897914820f42a17a8d7d37df310d2dfad1c82ebe5f539cc5c765f916752a'
PCRE2_URL = 'https://dl-cdn.alpinelinux.org/alpine/v3.24/main/x86_64/pcre2-10.49-r0.apk'
TIFF_SHA256 = '757ce87ebe4923a6be9869d026e250958ca09696529c464781e8a91d2b81670b'
TIFF_URL = 'https://dl-cdn.alpinelinux.org/alpine/v3.24/main/x86_64/tiff-4.7.2-r0.apk'


class CreatorPhotoCspTests(unittest.TestCase):
    def test_object_urls_are_allowed_only_as_images(self):
        header = (ROOT / 'docker/web/security-headers.conf').read_text()
        policy = header.split('Content-Security-Policy "', 1)[1].split('" always;', 1)[0]
        directives = dict((part.strip().split(' ', 1) for part in policy.split(';')))
        self.assertEqual(directives, {
            'default-src': "'self'", 'base-uri': "'self'", 'object-src': "'none'",
            'frame-ancestors': "'none'", 'script-src': "'self'", 'style-src': "'self'",
            'img-src': "'self' data: blob:",
            'connect-src': "'self' https://identitytoolkit.googleapis.com https://securetoken.googleapis.com https://www.googleapis.com",
            'frame-src': "'self' https://www.youtube-nocookie.com", 'manifest-src': "'self'", 'worker-src': "'self'",
            'media-src': "'self' blob:",
        })


class UploadProxyContractTests(unittest.TestCase):
    def test_only_existing_upload_routes_receive_bounded_headroom(self):
        web = (ROOT / 'docker/web/nginx.conf').read_text()
        edge = (ROOT / 'docs/deployment/pilot-image-uploads.nginx.conf').read_text()
        single_origin = (ROOT / 'docs/deployment/pilot-single-origin.nginx.conf').read_text()
        self.assertIn('client_max_body_size 32k;', web)
        for text in (web, edge):
            self.assertIn('^/api/(business/deposit-requests|creator/photo)$', text)
            self.assertIn('^/api/creator/(creator-budgets/[^/]+/content/review|ugc/assignments/[^/]+/submit-review)$', text)
            self.assertEqual(text.count('client_max_body_size 5m;'), 1)
            self.assertEqual(text.count('client_max_body_size 101m;'), 1)
            self.assertEqual(text.count('proxy_request_buffering off;'), 1)
            self.assertNotIn('client_max_body_size 0;', text)
            self.assertIn('"code":"RequestTooLarge"', text)
        self.assertNotIn('location ^~ /api/ {', single_origin)
        self.assertIn('location /api/ {', single_origin)
        self.assertIn('COPY docker/web/api-proxy.conf', DOCKERFILE)


class ShellFixture(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory(prefix='v3-web-security-test-')
        self.addCleanup(directory.cleanup)
        self.root = pathlib.Path(directory.name)
        self.bin = self.root / 'bin'
        self.bin.mkdir()
        self.calls_file = self.root / 'calls.jsonl'
        self.env = {**os.environ, 'PATH': str(self.bin) + os.pathsep + os.environ['PATH'],
                    'WEB_TEST_CALLS': str(self.calls_file), 'WEB_TEST_FAIL': '',
                    'WEB_TEST_PACKAGE': 'libuuid-2.42.3-r1\nlibexpat-2.11.0-r0\npcre2-10.49-r0\ntiff-4.7.2-r0\nbusybox-1.37.0-r35\nbusybox-binsh-1.37.0-r35\nssl_client-1.37.0-r35\nnginx-1.30.9-r1', 'WEB_TEST_EXISTING': '',
                    'GITHUB_ACTIONS': 'true', 'GITHUB_REF': 'refs/heads/main',
                    'GITHUB_SHA': 'a' * 40, 'GITHUB_REPOSITORY_OWNER': 'HamiKi4',
                    'GITHUB_REPOSITORY': 'hamiki4/WeymelaV3', 'GITHUB_RUN_ID': '456',
                    'GITHUB_RUN_ATTEMPT': '1', 'GITHUB_OUTPUT': str(self.root / 'output'),
                    'VITE_FIREBASE_API_KEY': 'AIza' + 'a' * 35,
                    'VITE_FIREBASE_AUTH_DOMAIN': 'weymela-pilot.firebaseapp.com',
                    'VITE_FIREBASE_PROJECT_ID': 'weymela-pilot',
                    'V3_FIREBASE_TARGET': 'pilot',
                    'VITE_FIREBASE_APP_ID': '1:123456789:web:abcdef123456'}
        stub = '#!' + sys.executable + '\n' + textwrap.dedent('''\
            import json,os,pathlib,sys
            args=sys.argv[1:]
            tool=pathlib.Path(sys.argv[0]).name
            stage=tool
            if tool=='docker' and args[:2]==['buildx','build']: stage='build'
            if tool=='docker' and args[:1]==['run']:
                stage='identity' if '--entrypoint' in args and args[args.index('--entrypoint')+1]=='/bin/sh' else 'runtime'
            if tool=='apk' and args[:1]==['add']: stage='install'
            if tool=='apk' and args[:1]==['info']: stage='floor'
            call={'tool':tool,'args':args,'stage':stage}
            if tool=='sha256sum': call['stdin']=sys.stdin.read()
            with open(os.environ['WEB_TEST_CALLS'],'a') as stream:
                stream.write(json.dumps(call)+'\\n')
            if os.environ['WEB_TEST_FAIL']==stage: sys.exit(8)
            if tool=='git':
                if args == ['ls-files', '-z', '--', 'src/Weymela.Web']:
                    sys.stdout.write('src/Weymela.Web/package.json\\0')
                else:
                    print('a'*40)
            elif tool=='docker' and args[:3]==['buildx','imagetools','inspect']:
                if args[3].startswith('ghcr.io/'):
                    sys.exit(0 if os.environ['WEB_TEST_EXISTING'] else 1)
                print(json.dumps({'digest':'sha256:'+'b'*64}))
            elif stage=='runtime':
                print('musl-1.2.5-r0')
                print(os.environ['WEB_TEST_PACKAGE'])
            ''')
        # No real network, install, image build, runtime or removal can execute.
        for name in ('wget', 'sha256sum', 'apk', 'rm', 'docker', 'git'):
            path = self.bin / name
            path.write_text(stub)
            path.chmod(0o700)
        (self.root / 'src/Weymela.Web').mkdir(parents=True)
        (self.root / 'src/Weymela.Web/package.json').write_text('{}\n')

    def calls(self):
        return [json.loads(line) for line in self.calls_file.read_text().splitlines()] if self.calls_file.exists() else []

    def run_install(self, failure=''):
        runtime = DOCKERFILE.split('FROM ${WEB_IMAGE} AS runtime\n', 1)[1]
        body = runtime.split('RUN ', 1)[1].split('\nCOPY ', 1)[0]
        return subprocess.run(['sh', '-c', body], cwd=self.root,
                              env={**self.env, 'WEB_TEST_FAIL': failure},
                              text=True, capture_output=True, timeout=10)

    def run_build(self, component='web', **env):
        return subprocess.run(['bash', str(BUILD), component], cwd=self.root,
                              env={**self.env, **env}, text=True, capture_output=True, timeout=10)


class RuntimePackagePatchTests(ShellFixture):
    def test_only_fixed_signed_apk_is_installed_offline_after_checksum(self):
        result = self.run_install()
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls()

        packages = (
            ('busybox', 'a3b1ce37f7196f6996a01815b530cbabbef2240880d453302b5a6e5bc9f24dc2'),
            ('busybox-binsh', 'be137b9cc3e728ce2535d1f32eaeb7700865e7595562c61a2962913e21bf7b6e'),
            ('ssl_client', '80d68aab6e9dbab419e3c0b1db4ad09ba3bd383fcb70661508fc2f1a2625bbcf'),
        )

        version = '1.37.0-r35'
        base_url = 'https://dl-cdn.alpinelinux.org/alpine/v3.24/main/x86_64/'
        paths = [
            f'/tmp/{name}-{version}.apk'
            for name, _ in packages
        ]

        self.assertEqual(
            [call['tool'] for call in calls],
            ['wget'] * 3 + ['sha256sum'] * 3
            + ['apk'] * 4 + ['rm']
        )

        for index, (name, checksum) in enumerate(packages):
            path = paths[index]
            self.assertEqual(
                calls[index]['args'],
                ['-O', path, base_url + f'{name}-{version}.apk']
            )
            self.assertEqual(calls[index + 3]['args'], ['-c', '-'])
            self.assertEqual(
                calls[index + 3]['stdin'],
                checksum + '  ' + path + '\n'
            )
            self.assertEqual(
                calls[index + 7]['args'],
                ['info', '--installed', f'{name}={version}']
            )

        self.assertEqual(
            calls[6]['args'],
            ['add', '--no-cache', '--no-network'] + paths
        )
        self.assertEqual(calls[10]['args'], paths)

    def test_download_failure_cannot_install_package(self):
        self.assertNotEqual(self.run_install('wget').returncode, 0)
        self.assertEqual([call['tool'] for call in self.calls()], ['wget'])

    def test_checksum_mismatch_cannot_install_package(self):
        self.assertNotEqual(self.run_install('sha256sum').returncode, 0)
        self.assertNotIn('apk', [call['tool'] for call in self.calls()])

    def test_signature_or_dependency_failure_blocks_runtime_layer(self):
        self.assertNotEqual(self.run_install('install').returncode, 0)
        self.assertEqual(self.calls()[-1]['stage'], 'install')

    def test_installed_version_check_failure_is_not_ignored(self):
        self.assertNotEqual(self.run_install('floor').returncode, 0)
        self.assertEqual(self.calls()[-1]['stage'], 'floor')

    def test_no_general_upgrade_or_signature_bypass_and_nginx_stays_nonroot(self):
        runtime = DOCKERFILE.split('FROM ${WEB_IMAGE} AS runtime\n', 1)[1]
        self.assertNotRegex(runtime, r'--allow-untrusted|--force|--no-check-certificate|apk (?:upgrade|update)')
        self.assertLess(runtime.index('apk add'), runtime.index('USER 101:101'))
        self.assertIn('&& npm run build', DOCKERFILE)
        self.assertIn('COPY docker/web/security-headers.conf', runtime)
        self.assertIn('HEALTHCHECK ', runtime)


class HostedRuntimeGateTests(ShellFixture):
    def test_web_uses_locked_base_and_preserves_immutable_amd64_load_build(self):
        result = self.run_build()
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls()
        build = next(call['args'] for call in calls if call['stage'] == 'build')
        self.assertIn('WEB_IMAGE=' + BASE, build)
        self.assertIn('NODE_IMAGE=node:24-bookworm-slim@sha256:' + 'b' * 64, build)
        self.assertIn('--load', build)
        self.assertIn('--provenance=false', build)
        self.assertIn('V3_FIREBASE_TARGET=pilot', build)
        self.assertEqual(build[build.index('--platform') + 1], 'linux/amd64')
        self.assertEqual(build[build.index('--tag') + 1],
                         'ghcr.io/hamiki4/weymela-v3-web:v3-' + 'a' * 40 + '-run456-attempt1')
        self.assertNotIn('nginx:stable-alpine', [call['args'][3] for call in calls
                         if call['args'][:3] == ['buildx', 'imagetools', 'inspect']])
        self.assertIn(BASE, (self.root / '.artifacts/release/web-bases.txt').read_text())
        for value in (
            'VITE_FIREBASE_API_KEY=' + self.env['VITE_FIREBASE_API_KEY'],
            'VITE_FIREBASE_AUTH_DOMAIN=weymela-pilot.firebaseapp.com',
            'VITE_FIREBASE_PROJECT_ID=weymela-pilot',
            'VITE_FIREBASE_APP_ID=1:123456789:web:abcdef123456'):
            self.assertIn(value, build)
        self.assertIn('V3_SOURCE_COMMIT=' + 'a' * 40, build)
        fingerprint_arg = next(value for value in build if value.startswith('V3_FRONTEND_SOURCE_FINGERPRINT='))
        self.assertRegex(fingerprint_arg.split('=', 1)[1], r'^[a-f0-9]{64}$')
        self.assertNotIn('GOOGLE_APPLICATION_CREDENTIALS', ' '.join(build))
        self.assertNotIn('RESEND', ' '.join(build).upper())
        self.assertEqual((self.root / '.artifacts/release/web-firebase-project.txt').read_text(), 'weymela-pilot\n')
        self.assertEqual((self.root / '.artifacts/release/web-firebase-target.txt').read_text(), 'pilot\n')

    def test_production_web_build_requires_production_project_and_records_target(self):
        result = self.run_build(V3_FIREBASE_TARGET='production',
                                VITE_FIREBASE_API_KEY='AIza' + 'p' * 35,
                                VITE_FIREBASE_AUTH_DOMAIN='weymela-production.firebaseapp.com',
                                VITE_FIREBASE_PROJECT_ID='weymela-production',
                                VITE_FIREBASE_APP_ID='1:987654321:web:production123')
        self.assertEqual(result.returncode, 0, result.stderr)
        build = next(call['args'] for call in self.calls() if call['stage'] == 'build')
        self.assertIn('V3_FIREBASE_TARGET=production', build)
        self.assertIn('VITE_FIREBASE_PROJECT_ID=weymela-production', build)
        self.assertEqual((self.root / '.artifacts/release/web-firebase-project.txt').read_text(),
                         'weymela-production\n')
        self.assertEqual((self.root / '.artifacts/release/web-firebase-target.txt').read_text(),
                         'production\n')
        self.assertNotEqual(self.run_build(V3_FIREBASE_TARGET='production',
                                           VITE_FIREBASE_PROJECT_ID='weymela-pilot').returncode, 0)
        self.assertNotEqual(self.run_build(V3_FIREBASE_TARGET='other').returncode, 0)

    def test_missing_or_wrong_web_firebase_project_blocks_release_build(self):
        for key, value in (
            ('VITE_FIREBASE_API_KEY', ''),
            ('VITE_FIREBASE_AUTH_DOMAIN', ''),
            ('VITE_FIREBASE_PROJECT_ID', ''),
            ('VITE_FIREBASE_APP_ID', ''),
            ('VITE_FIREBASE_API_KEY', 'not-a-firebase-key'),
            ('VITE_FIREBASE_APP_ID', 'not-an-app-id'),
            ('VITE_FIREBASE_PROJECT_ID', 'other-project')):
            with self.subTest(key=key, value=value):
                self.assertNotEqual(self.run_build(**{key: value}).returncode, 0)

    def test_runtime_gate_inspects_exact_built_image_without_network_or_writes(self):
        result = self.run_build()
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = self.calls()
        runtime = next(call['args'] for call in calls if call['stage'] == 'runtime')
        identity = next(call['args'] for call in calls if call['stage'] == 'identity')
        built = next(call['args'] for call in calls if call['stage'] == 'build')
        fingerprint = next(value.split('=', 1)[1] for value in built
                           if value.startswith('V3_FRONTEND_SOURCE_FINGERPRINT='))
        expected_identity = ('EXPECTED_BUILD_IDENTITY={"commit":"' + 'a' * 40
                             + '","frontendSourceFingerprint":"' + fingerprint + '"}')
        self.assertIn('--env', identity)
        self.assertEqual(identity[identity.index('--env') + 1], expected_identity)
        self.assertEqual(identity[identity.index('--entrypoint') + 1], '/bin/sh')
        self.assertIn('/usr/share/nginx/html/build-identity.json', ' '.join(identity))
        self.assertEqual(runtime, ['run', '--rm', '--network', 'none', '--read-only', '--cap-drop', 'ALL',
                                  '--security-opt', 'no-new-privileges', '--entrypoint', '/sbin/apk',
                                  built[built.index('--tag') + 1], 'info', '-v'])
        self.assertIn('libuuid-2.42.3-r1\n', (self.root / '.artifacts/release/web-runtime-packages.txt').read_text())
        self.assertIn('libexpat-2.11.0-r0\n', (self.root / '.artifacts/release/web-runtime-packages.txt').read_text())
        self.assertTrue((self.root / 'output').read_text().startswith('image=ghcr.io/'))

    def test_runtime_identity_gate_failure_blocks_build_outputs(self):
        result = self.run_build(WEB_TEST_FAIL='identity')
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn('libuuid-2.42.3-r1', [call.get('stage') for call in self.calls()])
        self.assertFalse((self.root / 'output').exists())

    def test_vulnerable_runtime_version_cannot_emit_successful_build_outputs(self):
        result = self.run_build(WEB_TEST_PACKAGE='libuuid-2.42.1-r0')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / 'output').exists())

    def test_r0_is_insufficient_for_cve_2026_78408(self):
        result = self.run_build(WEB_TEST_PACKAGE='libuuid-2.42.3-r0')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / 'output').exists())

    def test_vulnerable_libexpat_cannot_emit_successful_build_outputs(self):
        result = self.run_build(WEB_TEST_PACKAGE='libuuid-2.42.3-r1\nlibexpat-2.8.4-r0')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / 'output').exists())

    def test_vulnerable_tiff_cannot_emit_successful_build_outputs(self):
        result = self.run_build(WEB_TEST_PACKAGE='libuuid-2.42.3-r1\nlibexpat-2.11.0-r0\npcre2-10.49-r0\ntiff-4.7.1-r0')
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse((self.root / 'output').exists())

    def test_missing_libuuid_cannot_emit_successful_build_outputs(self):
        self.assertNotEqual(self.run_build(WEB_TEST_PACKAGE='').returncode, 0)
        self.assertFalse((self.root / 'output').exists())

    def test_each_vulnerable_runtime_package_blocks_release(self):
        vulnerable_versions = (
            ('libuuid-2.42.3-r1', 'libuuid-2.42.3-r0'),
            ('libexpat-2.11.0-r0', 'libexpat-2.8.4-r0'),
            ('pcre2-10.49-r0', 'pcre2-10.48-r0'),
            ('tiff-4.7.2-r0', 'tiff-4.7.1-r0'),
            ('busybox-1.37.0-r35', 'busybox-1.37.0-r31'),
            ('busybox-binsh-1.37.0-r35', 'busybox-binsh-1.37.0-r31'),
            ('ssl_client-1.37.0-r35', 'ssl_client-1.37.0-r31'),
            ('nginx-1.30.9-r1', 'nginx-1.30.4-r1'),
        )

        baseline = self.env['WEB_TEST_PACKAGE']

        for fixed, vulnerable in vulnerable_versions:
            with self.subTest(package=vulnerable):
                self.assertIn(fixed, baseline)
                result = self.run_build(
                    WEB_TEST_PACKAGE=baseline.replace(fixed, vulnerable)
                )
                self.assertNotEqual(result.returncode, 0)
                self.assertFalse((self.root / 'output').exists())

    def test_image_build_failure_blocks_runtime_gate_and_outputs(self):
        self.assertNotEqual(self.run_build(WEB_TEST_FAIL='build').returncode, 0)
        self.assertNotIn('runtime', [call['stage'] for call in self.calls()])
        self.assertFalse((self.root / 'output').exists())

    def test_runtime_inspection_failure_blocks_build_outputs(self):
        self.assertNotEqual(self.run_build(WEB_TEST_FAIL='runtime').returncode, 0)
        self.assertFalse((self.root / 'output').exists())

    def test_non_ci_environment_cannot_build(self):
        self.assertNotEqual(self.run_build(GITHUB_ACTIONS='false').returncode, 0)
        self.assertEqual(self.calls(), [])

    def test_existing_release_tag_is_never_overwritten(self):
        self.assertNotEqual(self.run_build(WEB_TEST_EXISTING='true').returncode, 0)
        self.assertNotIn('build', [call['stage'] for call in self.calls()])

    def test_api_worker_do_not_install_or_inspect_web_package(self):
        for component in ('api', 'worker'):
            with self.subTest(component=component):
                result = self.run_build(component)
                self.assertEqual(result.returncode, 0, result.stderr)
        self.assertNotIn('runtime', [call['stage'] for call in self.calls()])
        for call in self.calls():
            if call['stage'] == 'build':
                self.assertFalse(any(arg.startswith(('WEB_IMAGE=', 'NODE_IMAGE=')) for arg in call['args']))

    def test_mandatory_scan_and_private_evidence_workflow_are_still_fail_closed(self):
        workflow = (ROOT / '.github/workflows/release.yml').read_text()
        scan = workflow.split('      - name: Scan before publishing;', 1)[1].split('\n      - ', 1)[0]
        for value in ('scanners: vuln,secret', 'severity: HIGH,CRITICAL', 'ignore-unfixed: false', "exit-code: '1'"):
            self.assertIn(value, scan)
        self.assertNotIn('if:', scan)
        self.assertNotIn('continue-on-error:', workflow)
        self.assertIn('needs: [validate, images, migrations]', workflow)
        self.assertIn("if: steps.attestation-policy.outputs.mode == 'enabled'", workflow)
        self.assertIn('path: .artifacts/diagnostics/${{ matrix.component }}-diagnostics.json', workflow)


if __name__ == '__main__':
    unittest.main()
