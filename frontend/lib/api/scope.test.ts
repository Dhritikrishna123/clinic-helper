import assert from "node:assert/strict";
import { test } from "node:test";
import { ScopeController } from "./scope.ts";

test("IDN17 / T11: old-scope responses are discarded after branch switch", () => {
  const controller = new ScopeController<{ branch: string }>();
  controller.switchScope("org_east", "br_east_1", 1);

  const req = controller.beginRequest();
  assert.equal(req.signal.aborted, false);
  assert.equal(req.capturedVersion, 1);

  // Switch to another branch while the previous request is still in flight.
  controller.switchScope("org_east", "br_east_2", 2);
  assert.equal(req.signal.aborted, true);
  assert.equal(controller.readCache("desk"), null);

  // Late response from branch 1 must be discarded.
  const applied = controller.applyResponse(req.capturedVersion, "desk", { branch: "br_east_1" });
  assert.equal(applied, false);
  assert.equal(controller.readCache("desk"), null);

  // Fresh response for branch 2 is accepted.
  const appliedNew = controller.applyResponse(controller.currentVersion, "desk", { branch: "br_east_2" });
  assert.equal(appliedNew, true);
  assert.deepEqual(controller.readCache("desk"), { branch: "br_east_2" });
});

test("S02: clearAll wipes cached state on logout or access revocation", () => {
  const controller = new ScopeController<{ secret: string }>();
  controller.switchScope("org_east", "br_east_1", 1);
  controller.applyResponse(1, "desk", { secret: "synthetic-data" });
  assert.ok(controller.readCache("desk"));

  controller.clearAll();
  assert.equal(controller.currentOrgId, null);
  assert.equal(controller.currentBranchId, null);
  assert.equal(controller.readCache("desk"), null);
});
