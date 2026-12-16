# Native SD playback

Tuya Intercom adds a connection stage to handshake failures in `lib/native_relay_playback.py` for redacted error reporting. The optional device filter in `lib/native_gateway.py` limits inventory enrichment to the paired camera.

This folder contains the native playback modules from [Wheemer/tuya-recordings](https://github.com/Wheemer/tuya-recordings/tree/24513d81f032d97e106782d052e149d236bd6c5d), copyright 2026 Wheemer, under the [MIT license](LICENSE.txt). Only the protocol library and its required constants are included. Tuya Intercom supplies its own setup, playback controls and storage.

The upstream project includes a modified [tuya-ipc-p2p-sdk](https://github.com/roquerodrigo/tuya-ipc-p2p-sdk), copyright Rodrigo Roque and contributors, under the [MIT license](vendor/tuya_ipc_p2p_sdk/LICENSE.txt). The native transport uses [TinyTuya](https://github.com/jasonacox/tinytuya), copyright Jason Cox and contributors, MIT.
