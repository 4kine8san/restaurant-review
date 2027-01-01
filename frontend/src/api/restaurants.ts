import client from "./client";
import { API_BASE_URL } from "../constants";
import type {
  Restaurant,
  RestaurantListResponse,
  RestaurantFormData,
  AutofillResult,
} from "../types";

export interface ListParams {
  keyword?: string;
  genre_id?: number | null;
  scene?: string;
  order?: string;
  page?: number;
}

export async function listRestaurants(
  params: ListParams,
  signal?: AbortSignal
): Promise<RestaurantListResponse> {
  const { data } = await client.get<RestaurantListResponse>("/restaurants/", { params, signal });
  return data;
}

export async function getRestaurant(id: number): Promise<Restaurant> {
  const { data } = await client.get<Restaurant>(`/restaurants/${id}/`);
  return data;
}

export async function createRestaurant(form: RestaurantFormData): Promise<Restaurant> {
  const { data } = await client.post<Restaurant>("/restaurants/", form);
  return data;
}

export async function updateRestaurant(
  id: number,
  form: Partial<RestaurantFormData>
): Promise<Restaurant> {
  const { data } = await client.put<Restaurant>(`/restaurants/${id}/`, form);
  return data;
}

export async function deleteRestaurant(id: number): Promise<void> {
  await client.delete(`/restaurants/${id}/`);
}

export async function autofillRestaurant(
  name: string,
  nearestStation: string
): Promise<AutofillResult> {
  const { data } = await client.post<AutofillResult>("/restaurants/autofill/", {
    name,
    nearest_station: nearestStation,
  });
  return data;
}

export function exportUrl(params: ListParams, format: "csv" | "json"): string {
  const q = new URLSearchParams();
  if (params.keyword) q.set("keyword", params.keyword);
  if (params.genre_id != null) q.set("genre_id", String(params.genre_id));
  if (params.scene) q.set("scene", params.scene);
  q.set("format", format);
  return `${API_BASE_URL}/restaurants/export/?${q.toString()}`;
}
