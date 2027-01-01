export interface Master {
  id: number;
  category: string;
  value: string;
  sort_order: number;
}

export interface PhotoMeta {
  id: number;
  sort_order: number;
  rotation: number;
}

export interface Restaurant {
  id: number;
  name: string;
  nearest_station: string | null;
  genre_id: number | null;
  genre_name: string | null;
  scene: string | null;
  stars: number | null;
  rating_overall: number | null;
  /** true なら rating_overall は食べログの値、false なら項目別の評価の平均 */
  is_overall_from_tabelog: boolean;
  rating_food: number | null;
  rating_service: number | null;
  rating_atmosphere: number | null;
  rating_cost_performance: number | null;
  rating_drinks: number | null;
  visit_date: string | null;
  review_comment: string | null;
  notes: string | null;
  address: string | null;
  phone: string | null;
  business_hours: string | null;
  regular_holiday: string | null;
  tabelog_id: string | null;
  thumbnail_photo_id: number | null;
  /** サムネイルの写真を回転した角度 */
  thumbnail_rotation: number;
  photo_count: number;
  created_at: string | null;
  updated_at: string | null;
  photos?: PhotoMeta[];
}

export interface RestaurantListResponse {
  total: number;
  page: number;
  per_page: number;
  items: Restaurant[];
}

export interface RestaurantFormData {
  name: string;
  nearest_station: string;
  genre_id: number | null;
  scene: string;
  stars: number | null;
  rating_overall: number | null;
  rating_food: number | null;
  rating_service: number | null;
  rating_atmosphere: number | null;
  rating_cost_performance: number | null;
  rating_drinks: number | null;
  visit_date: string;
  review_comment: string;
  notes: string;
  address: string;
  phone: string;
  business_hours: string;
  regular_holiday: string;
}

export interface AutofillResult {
  address: string | null;
  phone: string | null;
  business_hours: string | null;
  regular_holiday: string | null;
}
