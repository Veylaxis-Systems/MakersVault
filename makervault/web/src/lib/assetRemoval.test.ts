import { beforeEach, describe, expect, it, vi } from "vitest";

vi.mock("./api", () => ({
  deleteAsset: vi.fn(), removeProjectItem: vi.fn(),
  RelationshipCleanupRequiredError: class extends Error {
    constructor(public relationshipCount: number) { super("Cleanup required"); }
  },
}));
import { deleteAsset, removeProjectItem, RelationshipCleanupRequiredError } from "./api";
import { removeAssetFromView } from "./assetRemoval";

const asset = { id: "model", name: "Drone fuselage", filename: "drone.stl" };
describe("context-specific model removal", () => {
  beforeEach(() => vi.resetAllMocks());
  it("unlinks only the selected Project", async () => {
    expect(await removeAssetFromView(asset, "project-a", () => true)).toBe(true);
    expect(removeProjectItem).toHaveBeenCalledExactlyOnceWith("project-a", "model");
    expect(deleteAsset).not.toHaveBeenCalled();
  });
  it("cancellation has no effects", async () => {
    expect(await removeAssetFromView(asset, "project-a", () => false)).toBe(false);
    expect(removeProjectItem).not.toHaveBeenCalled();
    expect(deleteAsset).not.toHaveBeenCalled();
  });
  it("requires separate relationship cleanup consent", async () => {
    vi.mocked(removeProjectItem).mockRejectedValueOnce(new RelationshipCleanupRequiredError(2, "Cleanup required"));
    const confirm = vi.fn().mockReturnValueOnce(true).mockReturnValueOnce(false);
    expect(await removeAssetFromView(asset, "project-a", confirm)).toBe(false);
    expect(removeProjectItem).toHaveBeenCalledTimes(1);
    expect(deleteAsset).not.toHaveBeenCalled();
  });
  it("approved cleanup remains Project-scoped", async () => {
    vi.mocked(removeProjectItem).mockRejectedValueOnce(new RelationshipCleanupRequiredError(2, "Cleanup required"));
    expect(await removeAssetFromView(asset, "project-a", () => true)).toBe(true);
    expect(removeProjectItem).toHaveBeenLastCalledWith("project-a", "model", true);
    expect(deleteAsset).not.toHaveBeenCalled();
  });
  it("does not fall back to Trash after a failed unlink", async () => {
    vi.mocked(removeProjectItem).mockRejectedValueOnce(new Error("Network failed"));
    await expect(removeAssetFromView(asset, "project-a", () => true)).rejects.toThrow("Network failed");
    expect(deleteAsset).not.toHaveBeenCalled();
  });
  it("library removal explicitly explains the cross-Project effect", async () => {
    const confirm = vi.fn(() => true);
    await removeAssetFromView(asset, undefined, confirm);
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining("every Project"));
    expect(deleteAsset).toHaveBeenCalledExactlyOnceWith("model");
    expect(removeProjectItem).not.toHaveBeenCalled();
  });
});
