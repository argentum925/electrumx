import hashlib
import os
from types import SimpleNamespace

import pytest

from electrumx.lib.coins import Bitcoin, Namecoin
from electrumx.lib.hash import hash_to_hex_str
from electrumx.lib.merkle import Merkle
from electrumx.server.block_processor import BlockProcessor
from electrumx.server.db import DB

# DB.BLOCK_HASHES_BATCH_SIZE, written out so that a change of it fails these tests.
BATCH = 10_000
# More than two batches, and not a multiple of the batch size.
COUNT = 2 * BATCH + 7
REORG_LIMIT = 5


def make_headers(coin):
    '''Return COUNT headers; those of a coin with dynamic headers differ in length.'''
    if coin.STATIC_BLOCK_HEADERS:
        return [os.urandom(coin.BASIC_HEADER_SIZE) for _ in range(COUNT)]
    return [os.urandom(coin.BASIC_HEADER_SIZE + 33 * (n % 7)) for n in range(COUNT)]


def expected_hashes(coin, headers):
    size = coin.BASIC_HEADER_SIZE
    return [hashlib.sha256(hashlib.sha256(header[:size]).digest()).digest() for header in headers]


def make_db(coin, headers, tmp_path, monkeypatch):
    '''Return a DB whose header files hold the headers, and the header counts it later reads.

    The headers are written with the DB's own file code, as a flush writes them.
    '''
    monkeypatch.chdir(tmp_path)
    os.mkdir('meta')
    env = SimpleNamespace(coin=coin, db_dir=str(tmp_path), db_engine='leveldb', reorg_limit=REORG_LIMIT)
    db = DB(env)
    if headers:
        db.headers_file.write(0, b''.join(headers))
    if not coin.STATIC_BLOCK_HEADERS:
        db.headers_offsets_file.write(0, bytes(8))
        db.fs_update_header_offsets(offset_start=0, height_start=0, headers=headers)
    db.db_height = len(headers) - 1

    read_counts = []
    read_headers = db.read_headers

    async def counting_read_headers(start_height, count):
        read_counts.append(count)
        return await read_headers(start_height, count)

    db.read_headers = counting_read_headers
    return db, read_counts


@pytest.fixture(params=(Bitcoin, Namecoin), ids=('static headers', 'dynamic headers'))
def chain(request, tmp_path, monkeypatch):
    coin = request.param
    assert coin.STATIC_BLOCK_HEADERS == (coin is Bitcoin)
    headers = make_headers(coin)
    db, read_counts = make_db(coin, headers, tmp_path, monkeypatch)
    return db, expected_hashes(coin, headers), read_counts


@pytest.mark.asyncio
@pytest.mark.parametrize('start, count, reads', (
    # Up to a batch: one read.
    (0, 0, [0]), (0, 1, [1]), (COUNT - 1, 1, [1]),
    (0, BATCH - 1, [BATCH - 1]), (0, BATCH, [BATCH]), (3, BATCH, [BATCH]),
    # More: full batches, then the rest, if any.
    (0, BATCH + 1, [BATCH, 1]), (3, BATCH + 1, [BATCH, 1]), (BATCH - 1, BATCH + 2, [BATCH, 2]),
    (0, 2 * BATCH, [BATCH, BATCH]), (7, 2 * BATCH, [BATCH, BATCH]),
    (0, COUNT, [BATCH, BATCH, 7]), (3, COUNT - 3, [BATCH, BATCH, 4]),
))
async def test_block_hashes(chain, start, count, reads):
    db, expected, read_counts = chain
    assert await db.fs_block_hashes_rev(start, count) == expected[start:start + count]
    assert read_counts == reads


@pytest.mark.asyncio
async def test_block_hash_map_reads_in_batches(chain):
    '''The map built when the DB is opened holds every block, and no read is for the whole chain.'''
    db, expected, read_counts = chain
    await db._prep_bhash_to_bheight_map()
    assert db.bhash_to_bheight == {bhash: height for height, bhash in enumerate(expected)}
    assert sum(read_counts) == COUNT
    assert max(read_counts) <= BATCH < COUNT


@pytest.mark.asyncio
async def test_header_merkle_cache_reads_in_batches(chain):
    '''The cache built when the server has caught up is right, and no read is for the whole chain.'''
    db, expected, read_counts = chain
    await db.populate_header_merkle_cache()
    length = COUNT - 1 - REORG_LIMIT
    merkle = Merkle()
    depth_higher = merkle.tree_depth(length) // 2
    assert db.header_mc.length == length
    assert db.header_mc.level == merkle.level(expected[:length], depth_higher)
    assert sum(read_counts) == length
    assert max(read_counts) <= BATCH < length
    # A proof from the cache leads from a block hash to the root of all the hashes.
    for height in (0, BATCH - 1, BATCH, length - 1):
        branch, root = await db.header_branch_and_root(length, height)
        assert root == merkle.root(expected[:length])
        assert merkle.root_from_proof(expected[height], branch, height) == root


@pytest.mark.asyncio
@pytest.mark.parametrize('start, count', (
    (COUNT - 1, 2), (COUNT, 1), (0, COUNT + 1), (BATCH, COUNT), (7, 2 * BATCH + 1),
))
async def test_block_hashes_not_on_disk(chain, start, count):
    '''Hashes beyond the last header are refused, also when only a later batch is short or missing.'''
    db, _expected, _read_counts = chain
    with pytest.raises(DB.DBError):
        await db.fs_block_hashes_rev(start, count)


@pytest.mark.asyncio
async def test_deep_reorg_reads_in_batches(chain):
    '''A reorg deeper than a batch finds the blocks to back up, and no read is for more than a batch.'''
    db, expected, read_counts = chain
    first_orphan = COUNT - BATCH - 500

    async def daemon_hashes(start, count):
        hashes = expected[:first_orphan] + [bytes(32)] * (COUNT - first_orphan)
        return [hash_to_hex_str(bhash) for bhash in hashes[start:start + count]]

    env = SimpleNamespace(coin=db.coin, daemon_poll_interval_blocks_msec=1000)
    processor = BlockProcessor(env, db, SimpleNamespace(block_hex_hashes=daemon_hashes), notifications=None)
    processor.height = COUNT - 1
    start, last, hashes = await processor.reorg_hashes(None)
    assert (start, last) == (first_orphan, COUNT - 1)
    assert hashes == expected[first_orphan:]
    assert max(read_counts) <= BATCH < len(hashes)


@pytest.mark.asyncio
@pytest.mark.parametrize('coin', (Bitcoin, Namecoin))
async def test_block_hash_map_of_new_db(coin, tmp_path, monkeypatch):
    db, _read_counts = make_db(coin, [], tmp_path, monkeypatch)
    await db._prep_bhash_to_bheight_map()
    assert db.bhash_to_bheight == {}
