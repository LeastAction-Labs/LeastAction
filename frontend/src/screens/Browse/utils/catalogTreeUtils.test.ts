/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import assert from 'node:assert/strict';
import { test } from 'node:test';

import type { CatalogItem, CatalogNode } from '../../../components/browse/types.ts';
import { addPathToTree, findPathById } from './catalogTreeUtils.ts';

const item = (laui: string) => ({ laui, name: laui, item_type: 'folder' }) as CatalogItem;
const node = (laui: string, children: CatalogNode[] = []): CatalogNode => ({
  item: item(laui),
  children,
  parents: [],
});
const path = (tree: CatalogNode[], laui: string) => findPathById(tree, laui).map((i) => i.laui);

void test('a folder beyond the first page is added to the tree', () => {
  const tree = [node('account', [node('project', [node('first')])])];
  const added = addPathToTree(tree, ['account', 'project', 'late', 'deep'].map(item));
  assert.deepEqual(path(added, 'deep'), ['account', 'project', 'late', 'deep']);
  assert.deepEqual(path(added, 'first'), ['account', 'project', 'first']);
  assert.deepEqual(addPathToTree(added, ['account', 'project', 'late'].map(item)), added);
});

void test('a folder shared without its parents is not added', () => {
  const tree = [node('account')];
  assert.equal(addPathToTree(tree, [item('other'), item('folder')]), tree);
  assert.equal(addPathToTree(tree, []), tree);
});
