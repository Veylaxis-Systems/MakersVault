import { type Asset, deleteAsset, removeProjectItem, RelationshipCleanupRequiredError } from "./api";

// A Project action must never fall through to the library-wide Trash endpoint.
export async function removeAssetFromView(
  asset: Pick<Asset, "id" | "name" | "filename">,
  projectId: string | null | undefined,
  confirm: (message: string) => boolean,
): Promise<boolean> {
  const label = asset.name || asset.filename;
  if (projectId) {
    if (!confirm(`Remove "${label}" from this Project? The model, folders, versions, files and other Project memberships will remain unchanged.`)) return false;
    try {
      await removeProjectItem(projectId, asset.id);
    } catch (error) {
      if (!(error instanceof RelationshipCleanupRequiredError)) throw error;
      if (!confirm(`This item has ${error.relationshipCount} relationship(s) in this Project. Remove those relationships and this membership? The model and files will remain in the library.`)) return false;
      await removeProjectItem(projectId, asset.id, true);
    }
  } else {
    if (!confirm(`Move "${label}" to library Trash? This affects every Project using the model. You can restore it later.`)) return false;
    await deleteAsset(asset.id);
  }
  return true;
}
