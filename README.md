# ElectrumX - python electrum server

```
Licence: MIT
Original Author: Neil Booth
Current Maintainers: The Electrum developers
Language: Python (>= 3.10)
```

[![Latest PyPI package](https://badge.fury.io/py/e_x.svg)](https://pypi.org/project/e-x/)
[![Build Status](https://github.com/spesmilo/electrumx/actions/workflows/ci.yml/badge.svg?branch=master)](https://github.com/spesmilo/electrumx/actions/workflows/ci.yml)

This project is a fork of [kyuupichan/electrumx](https://github.com/kyuupichan/electrumx).
The original author dropped support for Bitcoin, which we intend to keep.

ElectrumX allows users to run their own Electrum server. It connects to your
full node and indexes the blockchain, allowing efficient querying of the history of
arbitrary addresses. The server can be exposed publicly, and joined to the public network
of servers via peer discovery. As of May 2020, a significant chunk of the public
Electrum server network runs ElectrumX.

### argentum

This fork serves argentum. Install it from this repository: `pip install e-x` installs the
original version, which is not up to date for argentum.
```
$ pip install "e_x[leveldb] @ git+https://github.com/argentum925/electrumx.git"
```
It needs a fully synced argentum node that keeps all blocks (not pruned). The settings it needs
at least, as environment variables (see [docs/environment.rst](docs/environment.rst)):
```
COIN=argentum
DB_ENGINE=leveldb
DB_DIRECTORY=/path/to/database
DAEMON_URL=http://rpcuser:rpcpassword@127.0.0.1:13581/
SERVICES=tcp://:50001
```

### Documentation

See [readthedocs](https://electrumx-spesmilo.readthedocs.io).

### Releases

Running from the latest git tag is always a safe bet, for which there are also releases on PyPI:
```
$ pip install e-x
```
