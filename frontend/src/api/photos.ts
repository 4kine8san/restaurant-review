import client from "./client";
import { API_BASE_URL } from "../constants";

export async function uploadPhoto(
  restaurantId: number,
  file: File
): Promise<{ id: number; sort_order: number }> {
  const form = new FormData();
  form.append("restaurant_id", String(restaurantId));
  form.append("photo", file);
  const { data } = await client.post("/photos/", form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

/** 時計回りに 90 度回転し、回転後の角度を返す */
export async function rotatePhoto(id: number): Promise<number> {
  const { data } = await client.put<{ rotation: number }>(`/photos/${id}/rotate/`);
  return data.rotation;
}

export async function reorderPhotos(photoIds: number[]): Promise<void> {
  await client.put("/photos/reorder/", { photo_ids: photoIds });
}

export async function deletePhoto(id: number): Promise<void> {
  await client.delete(`/photos/${id}/`);
}

// 回転すると同じ URL のまま画像が変わるため、角度を付けてブラウザーに取り直させる
const versioned = (url: string, rotation: number) => (rotation ? `${url}?v=${rotation}` : url);

export function photoUrl(id: number, rotation: number): string {
  return versioned(`${API_BASE_URL}/photos/${id}/`, rotation);
}

export function thumbUrl(id: number, rotation: number): string {
  return versioned(`${API_BASE_URL}/photos/${id}/thumb/`, rotation);
}
