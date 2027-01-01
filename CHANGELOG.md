# Changelog

## [2.0.5](https://github.com/markbeep/AudioBookRequest/compare/v2.0.4...v2.0.5) (2027-01-01)


### Documentation

* add security policy ([a57878e](https://github.com/markbeep/AudioBookRequest/commit/a57878eb1a3a41f5635808efbc53ee23a661fc0d))


### Continuous Integration

* update actions to Node 24 versions ([c832e98](https://github.com/markbeep/AudioBookRequest/commit/c832e98a3e7838f6a8f69a272225df79241d38f3))

## [2.0.4](https://github.com/markbeep/AudioBookRequest/compare/v2.0.3...v2.0.4) (2027-01-01)


### Bug Fixes

* **abs:** strip edition markers when checking if a book exists in library ([f98b544](https://github.com/markbeep/AudioBookRequest/commit/f98b54450122a43a37b5b189968b0693410c79d0))
* **abs:** tolerate author typos when checking if a book exists in library ([60fab15](https://github.com/markbeep/AudioBookRequest/commit/60fab15fd646e1dbd71272ac01af12ba3b3fb757))
* **init:** check for existing users in the database ([d33b4db](https://github.com/markbeep/AudioBookRequest/commit/d33b4db21870e7c86a546ff107e5d6d4244ffa3a))


### Continuous Integration

* push docker image to both ghcr and docker hub ([6a321a1](https://github.com/markbeep/AudioBookRequest/commit/6a321a1f2f5d1cbd59845d2e4d2c7306f33f1dd9))

## [2.0.3](https://github.com/markbeep/AudioBookRequest/compare/v2.0.2...v2.0.3) (2026-11-27)


### Bug Fixes

* fix sqlite DB migrations from deleting audiobook requests. Closes [#252](https://github.com/markbeep/AudioBookRequest/issues/252) ([113685e](https://github.com/markbeep/AudioBookRequest/commit/113685ef931f04e38f0bc080094c264bc483c615))

## [2.0.2](https://github.com/markbeep/AudioBookRequest/compare/v2.0.1...v2.0.2) (2026-11-25)


### Bug Fixes

* escape template output to prevent stored XSS. Closes [#248](https://github.com/markbeep/AudioBookRequest/issues/248) ([9dd37c4](https://github.com/markbeep/AudioBookRequest/commit/9dd37c4b3c3171fd222c1bf28186860b8a62bee0))
* fix manual edit form's additional-info textarea not being rendered correctly ([9dd37c4](https://github.com/markbeep/AudioBookRequest/commit/9dd37c4b3c3171fd222c1bf28186860b8a62bee0))
* use NullPool to stop database pool exhaustion. Closes [#251](https://github.com/markbeep/AudioBookRequest/issues/251)? ([5745b28](https://github.com/markbeep/AudioBookRequest/commit/5745b284b25c244210774b0012e07ba298d3fb46))


### Dependencies

* bump dependencies ([8536304](https://github.com/markbeep/AudioBookRequest/commit/85363043663e447bd510e357e4098a7f106f0f68))


### Tests

* rename issue-specific tests into behavior-named tests ([9dd37c4](https://github.com/markbeep/AudioBookRequest/commit/9dd37c4b3c3171fd222c1bf28186860b8a62bee0))

## [2.0.1](https://github.com/markbeep/AudioBookRequest/compare/v2.0.0...v2.0.1) (2026-11-12)


### Bug Fixes

* fix wishlists caching bringing back already fulfilled books ([4c1fb97](https://github.com/markbeep/AudioBookRequest/commit/4c1fb97ebdd1188021682d463753cd8c3d023073))

## [2.0.0](https://github.com/markbeep/AudioBookRequest/compare/v1.11.0...v2.0.0) (2026-11-12)


### ⚠ BREAKING CHANGES

* rename terminology of request "downloaded" to "fulfilled" for more clarity
* notification event values are now `onFulfilled` and `onFailedFulfillment` (API responses and `{eventType}` expansion; before: `onSuccessfulDownload`/`onFailedDownload`)

### Features

* add 'Add Note' button for admins to indicate why a request can't be fulfilled ([c4af05d](https://github.com/markbeep/AudioBookRequest/commit/c4af05dbb6c9946e09b753a67321aba0beb5b4fb))


### Documentation

* update readme docker-install instruction to use the v2 image ([046d9ea](https://github.com/markbeep/AudioBookRequest/commit/046d9eabb81273ed7cd1d1356de42896018d5b18))


### Styles

* optimize wishlist/request pages for mobile use ([d4b2744](https://github.com/markbeep/AudioBookRequest/commit/d4b27449d53c71ce19ff225744d510dab68ae026))


### Miscellaneous Chores

* deprecate `/api/requests?filter=downloaded|not_downloaded`, use `/api/requests?filter=fulfilled|not_fulfilled` ([45c3c86](https://github.com/markbeep/AudioBookRequest/commit/45c3c86f21b2cc74aeb6513ab36cf500d8c2a9ff))
* deprecate `/api/requests/{asin}/downloaded`, use `/api/requests/{asin}/fulfilled` ([45c3c86](https://github.com/markbeep/AudioBookRequest/commit/45c3c86f21b2cc74aeb6513ab36cf500d8c2a9ff))
* deprecate `/api/requests/manual/{id}/downloaded`, use `/api/requests/manual/{id}/fulfilled` ([45c3c86](https://github.com/markbeep/AudioBookRequest/commit/45c3c86f21b2cc74aeb6513ab36cf500d8c2a9ff))
* deprecate `exclude_downloaded` on `/api/recommendations/*`, use `exclude_fulfilled` ([45c3c86](https://github.com/markbeep/AudioBookRequest/commit/45c3c86f21b2cc74aeb6513ab36cf500d8c2a9ff))
* keep `downloaded` in API responses as a deprecated alias for `fulfilled` ([45c3c86](https://github.com/markbeep/AudioBookRequest/commit/45c3c86f21b2cc74aeb6513ab36cf500d8c2a9ff))


### Code Refactoring

* rename terminology of request "downloaded" to "fulfilled" for more clarity ([45c3c86](https://github.com/markbeep/AudioBookRequest/commit/45c3c86f21b2cc74aeb6513ab36cf500d8c2a9ff))

## [1.11.0](https://github.com/markbeep/AudioBookRequest/compare/v1.10.8...v1.11.0) (2026-10-27)


### Features

* add chaptarr support ([a083844](https://github.com/markbeep/AudioBookRequest/commit/a0838443a86cf742d0b0b50e4e6d09da1ebcb7fd))
* add logs page on settings page. Closes [#18](https://github.com/markbeep/AudioBookRequest/issues/18) ([418b40c](https://github.com/markbeep/AudioBookRequest/commit/418b40cd3a01f9062e906b40489d7da42aaeb403))


### Bug Fixes

* **api:** fix API endpoints to all support JSON and have correct OpenAPI documentation ([c7d1006](https://github.com/markbeep/AudioBookRequest/commit/c7d10062c60efb1bf08762fd304cfd7e83825da9))
* fix two requests being sent concurrently when searching causing a database lockup. Closes [#219](https://github.com/markbeep/AudioBookRequest/issues/219) ([1c27600](https://github.com/markbeep/AudioBookRequest/commit/1c276004900a52c5c511872a70e2204ef7d60683))
* remove toastify.js trying to fetch source-map from /sm/e1ebbf…617.map ([71a5b79](https://github.com/markbeep/AudioBookRequest/commit/71a5b790dca28a4f1903616009f16ee8b4bd7c4b))


### Dependencies

* move root path to server configuration ([624bac9](https://github.com/markbeep/AudioBookRequest/commit/624bac95d00102b169aa8279312bfd755cb0cd54))
* update dependencies ([16535f8](https://github.com/markbeep/AudioBookRequest/commit/16535f8f5579cdabf55691ad5c5dba0098e4c98c))


### Documentation

* add ABR MCP server to README. Closes [#238](https://github.com/markbeep/AudioBookRequest/issues/238) ([0432285](https://github.com/markbeep/AudioBookRequest/commit/0432285d47646604f6f89b64d85894679cae6784))
* update AI-use in contribution document ([5ba76f1](https://github.com/markbeep/AudioBookRequest/commit/5ba76f1da3905d88b48dbb6d6692b9502b57c0ba))


### Tests

* add local docker-compose testing setup ([a083844](https://github.com/markbeep/AudioBookRequest/commit/a0838443a86cf742d0b0b50e4e6d09da1ebcb7fd))

## [1.10.8](https://github.com/markbeep/AudioBookRequest/compare/v1.10.7...v1.10.8) (2026-10-19)


### Bug Fixes

* adapt to SQLAlchemy 2.1 and Postgres ([6a682b1](https://github.com/markbeep/AudioBookRequest/commit/6a682b14166e78e99586a117b2c492f1a8657e8f))
* allow clearing indexer config and bare static URLs ([ee64a57](https://github.com/markbeep/AudioBookRequest/commit/ee64a574a191dd306866f2f9e2f6a73a2d4ac0c4))
* **api:** add missing response models for API docs ([6e26083](https://github.com/markbeep/AudioBookRequest/commit/6e260833972e078b033dde7646659ed5434896d8))
* **cache:** give each cache instance its own dict ([663fa5e](https://github.com/markbeep/AudioBookRequest/commit/663fa5e0f6576588ccbabdfd6143ff867573e5fd))
* fix api endpoints for recommendations having wrong response-model listed ([f96d7e3](https://github.com/markbeep/AudioBookRequest/commit/f96d7e38747ba25ed3d5c733703a992cff17f125))
* fix manual request being overshadowed by /{asin} endpoint ([f96d7e3](https://github.com/markbeep/AudioBookRequest/commit/f96d7e38747ba25ed3d5c733703a992cff17f125))
* hide popular section when it has no books to show ([86d3476](https://github.com/markbeep/AudioBookRequest/commit/86d34765ff01dd2efcd8c506a175830303674337))
* render recommendation sections and guard empty search terms. Closes [#237](https://github.com/markbeep/AudioBookRequest/issues/237) ([2f499ef](https://github.com/markbeep/AudioBookRequest/commit/2f499ef45abb0dc59d556b910f5916775f859fc1))
* return 400 for misconfigured Audiobookshelf ([a778159](https://github.com/markbeep/AudioBookRequest/commit/a7781595ba1fa6f46f81b37b783eab04c9770c25))
* return JSON errors from API endpoints instead of toasts ([1536aeb](https://github.com/markbeep/AudioBookRequest/commit/1536aebc49620478d6d88236dbe820bcf12b1010))
* surface Prowlarr download errors and handle magnet redirects. Closes [#229](https://github.com/markbeep/AudioBookRequest/issues/229), [#220](https://github.com/markbeep/AudioBookRequest/issues/220) ([da5d876](https://github.com/markbeep/AudioBookRequest/commit/da5d8765495a4514d7250aebdf06635bcf06e109))


### Styles

* fix ruff 0.17 findings ([0eefd0d](https://github.com/markbeep/AudioBookRequest/commit/0eefd0dd0eca469f809509449cd5c04e31bdabaf))


### Miscellaneous Chores

* **deps:** upgrade dependencies ([8f53d62](https://github.com/markbeep/AudioBookRequest/commit/8f53d62364b2313285d6141ebae1619c5776f828))


### Tests

* add pytest endpoint and unit testing ([d771e70](https://github.com/markbeep/AudioBookRequest/commit/d771e702b3d4b578530e329418996ad92e910bd2))

## [1.10.7](https://github.com/markbeep/AudioBookRequest/compare/v1.10.6...v1.11.0) (2026-08-21)


### Features

* add 'Click to enlarge' for covers ([d9e5c3e](https://github.com/markbeep/AudioBookRequest/commit/d9e5c3e9e5c7f17d24aad4a06c2affdfa135ee79))


### Bug Fixes

* add missing commit to start_download. Closes [#221](https://github.com/markbeep/AudioBookRequest/issues/221) ([92f7098](https://github.com/markbeep/AudioBookRequest/commit/92f70984e6e45eff9c2577388ddc0a62d20019c2))


### Continuous Integration

* update github action to use mise packages and just ([6e73bf3](https://github.com/markbeep/AudioBookRequest/commit/6e73bf32d5e8711ab2d8df8999de78fbbf3aa0ba))

## [1.10.6](https://github.com/markbeep/AudioBookRequest/compare/v1.10.5...v1.10.6) (2026-07-21)


### Bug Fixes

* ABS downloaded-check was not invoked ([0c43e54](https://github.com/markbeep/AudioBookRequest/commit/0c43e54bb390931affa42977c1e2f688d842c95a))


### Dependencies

* update dependencies ([c93c45c](https://github.com/markbeep/AudioBookRequest/commit/c93c45cb3427e8ab0a8490d23fabc15b7f69dfd7))

## [1.10.5](https://github.com/markbeep/AudioBookRequest/compare/v1.10.4...v1.10.5) (2026-05-28)


### Bug Fixes

* fix selected region not being propagated to internal search. Closes [#210](https://github.com/markbeep/AudioBookRequest/issues/210) ([976d2fc](https://github.com/markbeep/AudioBookRequest/commit/976d2fc93922586e4f50cab4c2e5ebb97d887b58))
* send along ASIN in notifications for requests. Closes [#215](https://github.com/markbeep/AudioBookRequest/issues/215) ([95ceba2](https://github.com/markbeep/AudioBookRequest/commit/95ceba2c3625c9adcbc8de801463967b5424deeb))


### Dependencies

* update python dependencies ([a262d81](https://github.com/markbeep/AudioBookRequest/commit/a262d816b2f9b52885874fb0fc956d3829093a18))
* update python dependencies ([27e0985](https://github.com/markbeep/AudioBookRequest/commit/27e0985172bddda97ea04d49cf694296a747b65a))


### Documentation

* add listenarr as an alternative. Closes [#211](https://github.com/markbeep/AudioBookRequest/issues/211) ([e6688ad](https://github.com/markbeep/AudioBookRequest/commit/e6688ad3565ad01ea1e2eed2eaa9c589685e7cdf))


### Continuous Integration

* update jinja test script ([b81443d](https://github.com/markbeep/AudioBookRequest/commit/b81443ddbb33ccd75dd5d350ca5e966baecd6c52))

## [1.10.4](https://github.com/markbeep/AudioBookRequest/compare/v1.10.3...v1.10.4) (2026-04-08)


### Dependencies

* update vulnerable dependencies ([dcc962e](https://github.com/markbeep/AudioBookRequest/commit/dcc962e8be73448f628e1abe5a2f16ad43a4e9f2))


### Miscellaneous Chores

* fix typing errors ([8e4a737](https://github.com/markbeep/AudioBookRequest/commit/8e4a7372a8cfb088c122c2513bdc1fafe5e956d0))

## [1.10.3](https://github.com/markbeep/AudioBookRequest/compare/v1.10.2...v1.10.3) (2026-03-11)


### Bug Fixes

* **notifications:** fix two `onSuccessfulDownload` notifications being sent out when downloading a source ([4d3cfd4](https://github.com/markbeep/AudioBookRequest/commit/4d3cfd480135298386332d0f83bd444ec53f9cc0))
* **settings:** fix setting errors not properly showing in console ([1d70dbe](https://github.com/markbeep/AudioBookRequest/commit/1d70dbe329976df7ea7cc17c2b32f16d5463da48))
* **settings:** fix updating notifications not allowing for empty headers ([1d70dbe](https://github.com/markbeep/AudioBookRequest/commit/1d70dbe329976df7ea7cc17c2b32f16d5463da48))

## [1.10.2](https://github.com/markbeep/AudioBookRequest/compare/v1.10.1...v1.10.2) (2026-02-27)


### Features

* **notifications:** add {joinedUsers} and {joinedUsersExtraData} for ", "-joined strings of all requesters ([c582ecb](https://github.com/markbeep/AudioBookRequest/commit/c582ecbb798a046c42a5e010da5d190f1df7917a))


### Bug Fixes

* **notifications:** fill in {eventUser} and {eventUserExtraData} with first requester. Closes [#194](https://github.com/markbeep/AudioBookRequest/issues/194) ([c582ecb](https://github.com/markbeep/AudioBookRequest/commit/c582ecbb798a046c42a5e010da5d190f1df7917a))
* **search:** fix search not correctly refreshing requests when cached ([77a96fb](https://github.com/markbeep/AudioBookRequest/commit/77a96fb7569155298118af78e24ce0eccd2d748d))


### Continuous Integration

* remove deprecated set-output from build action ([d8d4b0a](https://github.com/markbeep/AudioBookRequest/commit/d8d4b0aac149504a4ec1d24c95630e45e50dd4b2))

## [1.10.1](https://github.com/markbeep/AudioBookRequest/compare/v1.10.0...v1.10.1) (2026-02-25)


### Bug Fixes

* fix audiobook with missing cover not being handled correctly ([91e3fcc](https://github.com/markbeep/AudioBookRequest/commit/91e3fcc1ad7861f3a100096b2734cffde242f0a7))
* **home:** fix books not being correctly linked to audible on home-page book cards. Closes [#197](https://github.com/markbeep/AudioBookRequest/issues/197) ([6aba7aa](https://github.com/markbeep/AudioBookRequest/commit/6aba7aae7a1a81ffd154541aa186c524ef528756))
* **settings:** fix headers JSON being incorrectly displayed when editing a notification ([75944df](https://github.com/markbeep/AudioBookRequest/commit/75944dfaee6236973246ccd7e44d192401b6548a))

## [1.10.0](https://github.com/markbeep/AudioBookRequest/compare/v1.9.0...v1.10.0) (2026-02-22)


### Features

* add ability for querying custom categories on prowlarr ([8fee7b8](https://github.com/markbeep/AudioBookRequest/commit/8fee7b84fac18c460ba7192c45d109686e284a6b))
* Add bookCover as possible notification attribute. Use placeholder for manual and test notifications. ([3dd2442](https://github.com/markbeep/AudioBookRequest/commit/3dd244264cc2ce7815cfe5aa8166d17dee510b99))
* add button for admin to more easily see who requested what. Closes [#149](https://github.com/markbeep/AudioBookRequest/issues/149) ([86065ef](https://github.com/markbeep/AudioBookRequest/commit/86065ef5f319ecafb68a2c9979bf232f6ad84365))
* add option to query sources for manuel requests ([c94cac9](https://github.com/markbeep/AudioBookRequest/commit/c94cac9b9d445542a01888e22d13c738d0fb6a8c))
* add placeholder to prowlarr settings for clarity. Closes [#179](https://github.com/markbeep/AudioBookRequest/issues/179) ([54554a3](https://github.com/markbeep/AudioBookRequest/commit/54554a36db85527a74da0dead841e4a480f3c13d))
* automatic OIDC protocol detection with proxy header validation ([f9d1bb7](https://github.com/markbeep/AudioBookRequest/commit/f9d1bb72f5461bb27e3b6b323a0d4575f0515420))
* censor usernames in log messages by default to make it easier and less personal to share logs ([2dd8559](https://github.com/markbeep/AudioBookRequest/commit/2dd855951d795d96536092da3e46061994beda3f))
* update API endpoints to support both API key auth and session ([ed62d5e](https://github.com/markbeep/AudioBookRequest/commit/ed62d5e7a1d8aaf7ffe10a9c4ed88bfca1e60b1a))


### Bug Fixes

* add more strict heuristic for ranking ([386d835](https://github.com/markbeep/AudioBookRequest/commit/386d8353fae14a08ce187812c2bde3fc6b49bc57))
* Cannot change password if none or oidc login type is used. Closes [#68](https://github.com/markbeep/AudioBookRequest/issues/68) ([a0d6e67](https://github.com/markbeep/AudioBookRequest/commit/a0d6e67188fa9298f2f2357fc79b6caab41bd8e0))
* fix book cards crashing the page when auto-download is enabled ([de88aea](https://github.com/markbeep/AudioBookRequest/commit/de88aea061d445179d571e907870655829deec3a))
* fix forced oidc login type not redirecting correctly. Closes [#143](https://github.com/markbeep/AudioBookRequest/issues/143) ([ae7c679](https://github.com/markbeep/AudioBookRequest/commit/ae7c67922ce3a48734ad09d51f2e04e9afb5cd6f))
* fix group by clause breaking popular recommendations for postgres. Closes [#187](https://github.com/markbeep/AudioBookRequest/issues/187) ([a24dbda](https://github.com/markbeep/AudioBookRequest/commit/a24dbda0167135008b71216d1341c21da8a2ea47))
* fix long names from breaking index page ([9ed4e4a](https://github.com/markbeep/AudioBookRequest/commit/9ed4e4a0c606a045502f1dc7fc68d7244ce7ff3e))
* fix oidc flow not redirecting correctly with base url set. Closes [#159](https://github.com/markbeep/AudioBookRequest/issues/159) ([f5256f1](https://github.com/markbeep/AudioBookRequest/commit/f5256f1adb6e74fcc8689976b5024fe26c43ee5b))
* fix sources page crashing ([8fee7b8](https://github.com/markbeep/AudioBookRequest/commit/8fee7b84fac18c460ba7192c45d109686e284a6b))
* remove dependency on audimeta/audnexus ([fd159b0](https://github.com/markbeep/AudioBookRequest/commit/fd159b06739bbaff70a85976a520851da555f878))


### Performance Improvements

* vastly reduce the amount of outgoing requests to audible when searching/viewing recommendations ([fd159b0](https://github.com/markbeep/AudioBookRequest/commit/fd159b06739bbaff70a85976a520851da555f878))


### Dependencies

* update dependencies in response to the vulnerability in the cryptography library ([f573fb1](https://github.com/markbeep/AudioBookRequest/commit/f573fb1e698b51ba8ba334d60b7524eed78960b8))
* update vulnerable python-multipart dependency ([7d83db7](https://github.com/markbeep/AudioBookRequest/commit/7d83db76e14bac00655f1f792d1ce629246d2a6d))


### Documentation

* add small example for authelia oidc. Closes [#150](https://github.com/markbeep/AudioBookRequest/issues/150) ([6f85ed5](https://github.com/markbeep/AudioBookRequest/commit/6f85ed58967094f04db126c5a5313b455847f3e0))
* fix README links leading to wiki ([60dd0e4](https://github.com/markbeep/AudioBookRequest/commit/60dd0e497418c33e382a3fd6d32671a0aa076098))
* remove hugo docs and migrate to github wiki ([a7d4cb3](https://github.com/markbeep/AudioBookRequest/commit/a7d4cb3f781046c48f341386a3f44d6d97f81344))


### Miscellaneous Chores

* add bug report template ([f8306b2](https://github.com/markbeep/AudioBookRequest/commit/f8306b2f7417c4cae0c95bc466e7143fb85b1498))
* add contribution guidelines ([#181](https://github.com/markbeep/AudioBookRequest/issues/181)) ([cc15d3c](https://github.com/markbeep/AudioBookRequest/commit/cc15d3c1ce63d93445456ff2a023cf45f445b7d5))
* group grid of buttons on wishlist pages ([4e2ddc9](https://github.com/markbeep/AudioBookRequest/commit/4e2ddc9f1e77b405048a2100449e6f40737c7e85))


### Code Refactoring

* update templating library to jinjax and reorganize file structure. Closes [#186](https://github.com/markbeep/AudioBookRequest/issues/186) ([0e13e1a](https://github.com/markbeep/AudioBookRequest/commit/0e13e1a1dec8ccdba58f8a1c7ad4fd653cc3da86))


### Continuous Integration

* add jinjax tests to prevent undefined variable usage ([b735134](https://github.com/markbeep/AudioBookRequest/commit/b7351341a5cbafcdcc4b897f53e601f57d786399))
* fix wrong types and incorrectly formatted files ([2735079](https://github.com/markbeep/AudioBookRequest/commit/273507915c23e6df3ba810e63377b45e378fb87a))
* run build/test pipeline on pull requests ([f5de040](https://github.com/markbeep/AudioBookRequest/commit/f5de040b08edbe2c6b36199feb2919790b123400))

## [1.9.0](https://github.com/markbeep/AudioBookRequest/compare/v1.8.0...v1.9.0) (2026-01-24)


### Features

* add book recommendations on home page. Closes [#109](https://github.com/markbeep/AudioBookRequest/issues/109) ([e971dd3](https://github.com/markbeep/AudioBookRequest/commit/e971dd321af13c844e4e01d46617780608ca05ba))
* add loose Audiobookshelf integration. Closes [#103](https://github.com/markbeep/AudioBookRequest/issues/103) ([c4f6b8c](https://github.com/markbeep/AudioBookRequest/commit/c4f6b8c02eea9dc903b173ec200afc038bc5822d))
* all website operations can now be handled using the REST API (Closes [#135](https://github.com/markbeep/AudioBookRequest/issues/135)) ([#176](https://github.com/markbeep/AudioBookRequest/issues/176)) ([0dff1f3](https://github.com/markbeep/AudioBookRequest/commit/0dff1f38c8adc8b9f0942ec1ce85d9a05b7d7888))
* allow non-admins to delete their requests. Closes [#171](https://github.com/markbeep/AudioBookRequest/issues/171) ([096d04e](https://github.com/markbeep/AudioBookRequest/commit/096d04e33d055a5bc0c28b4f4b41c5a783b53b40))


### Bug Fixes

* fix missing fetch for js files in dockerfile ([5b985d2](https://github.com/markbeep/AudioBookRequest/commit/5b985d2eaf1db075d3c2f55016907bfc6d91ca08))
* fix search breaking completely when a cached result has been deleted. Closes [#141](https://github.com/markbeep/AudioBookRequest/issues/141) ([096d04e](https://github.com/markbeep/AudioBookRequest/commit/096d04e33d055a5bc0c28b4f4b41c5a783b53b40))
* make inputs on download settings page editable ([0dff1f3](https://github.com/markbeep/AudioBookRequest/commit/0dff1f38c8adc8b9f0942ec1ce85d9a05b7d7888))
* show prowlarr responses in the log when the response is invalid JSON ([096d04e](https://github.com/markbeep/AudioBookRequest/commit/096d04e33d055a5bc0c28b4f4b41c5a783b53b40))


### Performance Improvements

* minimize HTML while templating ([63c9d14](https://github.com/markbeep/AudioBookRequest/commit/63c9d147b56867b1444ab2f8f2f33fbfe5e4fe62))


### Dependencies

* update all dependencies ([6727dc6](https://github.com/markbeep/AudioBookRequest/commit/6727dc67ba643e84de5cbc6e6b5259872e3cf9ed))


### Miscellaneous Chores

* add daisyui install to justfile for local development ([6727dc6](https://github.com/markbeep/AudioBookRequest/commit/6727dc67ba643e84de5cbc6e6b5259872e3cf9ed))
* add tools section to readme ([9140ba8](https://github.com/markbeep/AudioBookRequest/commit/9140ba8e0c8b8a3b034354f328e0d1ec9690304d))
* fix uv python version ([6bfba44](https://github.com/markbeep/AudioBookRequest/commit/6bfba44536de66a80000f5ce334440101f522194))
* send along User-Agent in headers on API calls ([d3a9f34](https://github.com/markbeep/AudioBookRequest/commit/d3a9f3411aaa923e570a6bbd629fa05e2d4df923))
* switch to GPLv3 license ([2300d25](https://github.com/markbeep/AudioBookRequest/commit/2300d25347f5b82218c1f26600122f4aa0009d6c))


### Code Refactoring

* replace "older" `Optional` typings with `|None` ([6727dc6](https://github.com/markbeep/AudioBookRequest/commit/6727dc67ba643e84de5cbc6e6b5259872e3cf9ed))
* rework how audiobooks are cached and how requests are handled ([#175](https://github.com/markbeep/AudioBookRequest/issues/175)) ([096d04e](https://github.com/markbeep/AudioBookRequest/commit/096d04e33d055a5bc0c28b4f4b41c5a783b53b40))


### Tests

* change type checker to strict basedpyright and fix up typing issues ([096d04e](https://github.com/markbeep/AudioBookRequest/commit/096d04e33d055a5bc0c28b4f4b41c5a783b53b40))
* switch from pyright to pyrefly for typing ([63c9d14](https://github.com/markbeep/AudioBookRequest/commit/63c9d147b56867b1444ab2f8f2f33fbfe5e4fe62))


### Build System

* split up and minimize Dockerfile and image size ([#172](https://github.com/markbeep/AudioBookRequest/issues/172)) ([23aaf16](https://github.com/markbeep/AudioBookRequest/commit/23aaf169d703f9b6469c2e6e3b55abead1b6b9f1))

## [1.8.0](https://github.com/markbeep/AudioBookRequest/compare/v1.7.0...v1.8.0) (2025-10-04)


### Features

* add postgresql support ([abd75a9](https://github.com/markbeep/AudioBookRequest/commit/abd75a96dad8f7e96a0c564f3bf7625cdf5ee831))


### Bug Fixes

* correctly handle book metadata server being down ([399d82e](https://github.com/markbeep/AudioBookRequest/commit/399d82ed4e9d79ab968312067d258239863e0052))
* get infohash from magnet link ([6ac754e](https://github.com/markbeep/AudioBookRequest/commit/6ac754e2621fcbb31a6bbd32a270a1da7fafa30c))


### Miscellaneous Chores

* fix devcontainer ([05f505d](https://github.com/markbeep/AudioBookRequest/commit/05f505ddb30435b53bd7f6d64703ceaad2dd2271))
* install psycopg binary instead of non ([82f356f](https://github.com/markbeep/AudioBookRequest/commit/82f356f0cf0afbeb9e70e2ce49ac500d1fd6d554))

## [1.7.0](https://github.com/markbeep/AudioBookRequest/compare/v1.6.2...v1.7.0) (2025-09-18)


### Features

* Add user extra data field. Closes [#145](https://github.com/markbeep/AudioBookRequest/issues/145) ([47d939a](https://github.com/markbeep/AudioBookRequest/commit/47d939a987015dbfd15109aaa11e9a6ee6b8b5b3))


### Bug Fixes

* correctly handle initial user creation on forced login-type. Closes [#143](https://github.com/markbeep/AudioBookRequest/issues/143) ([f18fb02](https://github.com/markbeep/AudioBookRequest/commit/f18fb02ba9b50f5fb4399bb13549d2ca1be34a59))
* use the device preference for the default light/dark mode. Closes [#148](https://github.com/markbeep/AudioBookRequest/issues/148) ([03ec7b3](https://github.com/markbeep/AudioBookRequest/commit/03ec7b3a8335b749037ae9ad0255399e792b9169))


### Miscellaneous Chores

* add just for easier commands ([56eb319](https://github.com/markbeep/AudioBookRequest/commit/56eb319ac9c7bf12671da54c0f06d3d6f6c2525b))
* add motivation/features to readme ([7892ac8](https://github.com/markbeep/AudioBookRequest/commit/7892ac86b403fb41214a1d07f434ad9844460f65))
* format users.py ([1483f9f](https://github.com/markbeep/AudioBookRequest/commit/1483f9f98d9f2afc8b20ed95d93e88dcf8b36551))

## [1.6.2](https://github.com/markbeep/AudioBookRequest/compare/v1.6.1...v1.6.2) (2025-09-04)


### Bug Fixes

* html duplicating when changing account password ([8d86aa1](https://github.com/markbeep/AudioBookRequest/commit/8d86aa13a166655534838f90243b0a789aac7074))
* incorrectly redirecting from https to http ([9c6a002](https://github.com/markbeep/AudioBookRequest/commit/9c6a00258dd9d583913480afee42cde276f49eed)), closes [#140](https://github.com/markbeep/AudioBookRequest/issues/140)


### Miscellaneous Chores

* fix readme table ([7822f12](https://github.com/markbeep/AudioBookRequest/commit/7822f12b3807df0644e86170326c9a5130d8e6f7))

## [1.6.1](https://github.com/markbeep/AudioBookRequest/compare/v1.6.0...v1.6.1) (2025-08-28)


### Bug Fixes

* ignore missing booleans on REST api/local file indexer configs ([be3b9c5](https://github.com/markbeep/AudioBookRequest/commit/be3b9c54e54ad1cfb59931cac7a10bca0bb8e6c4))


### Code Refactoring

* separate 'enabled' logic of indexers ([5b24705](https://github.com/markbeep/AudioBookRequest/commit/5b24705f96bdb93a0a78149d9a7485c6c2e89096))

## [1.6.0](https://github.com/markbeep/AudioBookRequest/compare/v1.5.3...v1.6.0) (2025-08-22)


### Features

* add API endpoint to update indexers (mam_id). Closes [#122](https://github.com/markbeep/AudioBookRequest/issues/122) ([9b2cda3](https://github.com/markbeep/AudioBookRequest/commit/9b2cda30c01e8d024cc8e66fdef5cf0d46bc153f))
* update indexer configuration using a local file. Closes [#122](https://github.com/markbeep/AudioBookRequest/issues/122) ([c7bd803](https://github.com/markbeep/AudioBookRequest/commit/c7bd80377c9495e5519cd5a7ab4edc84f1b2a436))


### Code Refactoring

* split up settings router file into a file for each page ([c8279f0](https://github.com/markbeep/AudioBookRequest/commit/c8279f084784dd19bf02631eb31de8befab03eba))

## [1.5.3](https://github.com/markbeep/AudioBookRequest/compare/v1.5.2...v1.5.3) (2025-08-18)


### Bug Fixes

* correctly cache admin user when using the 'none' login type to prevent crashing ([990396a](https://github.com/markbeep/AudioBookRequest/commit/990396a519c0e186bb45a1206856f2922f88da2a))
* restore cached search results without crashing. Closes [#130](https://github.com/markbeep/AudioBookRequest/issues/130) ([b032fbc](https://github.com/markbeep/AudioBookRequest/commit/b032fbc92ee66dc31d9f37bc38fd6131fbeab626))


### Dependencies

* update packages ([9acec07](https://github.com/markbeep/AudioBookRequest/commit/9acec077c0995ac0e7c4db84035f091ca216cd93))


### Miscellaneous Chores

* release-please add changelog-sections ([1701143](https://github.com/markbeep/AudioBookRequest/commit/1701143bb304a20518dfab94c9b7cfbe7e779d9c))


### Code Refactoring

* use class-based authentication to automatically get generated in the OpenAPI specs ([8d08c89](https://github.com/markbeep/AudioBookRequest/commit/8d08c891c4be04919eae25e60b87ed5d250eedd8))

## [1.5.2](https://github.com/markbeep/AudioBookRequest/compare/v1.5.1...v1.5.2) (2025-08-16)


### Features

* add changelog modal when clicking version in the settings ([d07765f](https://github.com/markbeep/AudioBookRequest/commit/d07765f9241b5965914bcc4bbb34abe993c5d733))


### Bug Fixes

* hide wrong book requests and clear cache ([12d323b](https://github.com/markbeep/AudioBookRequest/commit/12d323b9faa9026e3343bdb4d66b31bdee8f96b0))

## [1.5.1](https://github.com/markbeep/AudioBookRequest/compare/v1.5.0...v1.5.1) (2025-08-16)


### Features

* add counters to wishlist pages ([1e93f72](https://github.com/markbeep/AudioBookRequest/commit/1e93f725af86caeefd9b7d44711bb06fb09f247d))
* allow editing of manual requests. Closes [#73](https://github.com/markbeep/AudioBookRequest/issues/73) ([7c549be](https://github.com/markbeep/AudioBookRequest/commit/7c549be1efcb219fe652d4c79f733c597ed297e5))


### Bug Fixes

* correctly always show all books on requests page as admin ([1e93f72](https://github.com/markbeep/AudioBookRequest/commit/1e93f725af86caeefd9b7d44711bb06fb09f247d))


### Miscellaneous Chores

* remove leading v from version number ([5de5cbf](https://github.com/markbeep/AudioBookRequest/commit/5de5cbfcd61c5f52f9fccb38190a42c26fc024a0))

## [1.5.0](https://github.com/markbeep/AudioBookRequest/compare/1.4.9...v1.5.0) (2025-08-16)

### Features

- add API: Users and Status/Health Endpoints ([#117](https://github.com/markbeep/AudioBookRequest/issues/117)) ([7d3e4fe](https://github.com/markbeep/AudioBookRequest/commit/7d3e4fedc672226afb858088e0d6fc5b7ec7604a))
- add more replacement options for download notifications ([3296af4](https://github.com/markbeep/AudioBookRequest/commit/3296af497032c5fa8e2c89b21770e7f259448011))
- add user api ([92a4018](https://github.com/markbeep/AudioBookRequest/commit/92a401879bb71439c8e0ada579c16799059f8748))
- add env variables for forcing login type and initializing username/password ([93a6315](https://github.com/markbeep/AudioBookRequest/commit/93a6315e304a829506136e90fde2f98af71625f9))

### Bug Fixes

- correct api key popup colors and cleanup unused code ([3e21d74](https://github.com/markbeep/AudioBookRequest/commit/3e21d7476df097f2410c3a0af3804ac499df47a6))
- oidc config not outputting errors on invalid endpoint url ([5a8f24c](https://github.com/markbeep/AudioBookRequest/commit/5a8f24cec07e59d39f1208e001c18c1b2f0b68a7))
- wrong color scheme in login/init pages ([5a8f24c](https://github.com/markbeep/AudioBookRequest/commit/5a8f24cec07e59d39f1208e001c18c1b2f0b68a7))
