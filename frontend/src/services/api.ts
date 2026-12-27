const API_BASE_URL =
  import.meta.env.VITE_API_BASE_URL || "http://localhost:8000/api";

export type AuthResponse = {
  access_token: string;
  token_type: string;
  expires_in_minutes: number;
  profile: {
    user_id: number;
    email: string;
    full_name: string;
    city: string;
    diet: "veg" | "egg" | "nonveg" | "jain";
    allergens: string[];
    max_budget_rupees: number | null;
    delivery_address: string;
  };
};

export type Dish = {
  id: string;
  restaurant_id: string;
  name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[] | null;
  price_paise: number;
  price_rupees: number;
  prep_minutes: number;
  rating: number;
  is_available: boolean;
  estimated_eta_minutes: number | null;
  is_eligible_for_user?: boolean | null;
  eligibility_reason?: string | null;
};

export type Restaurant = {
  id: string;
  name: string;
  city: string;
  cuisine: string;
  description: string;
  rating: number;
  is_open: boolean;
  dish_count: number;
  min_price_rupees: number | null;
  estimated_eta_minutes: number | null;
  matching_dishes?: Dish[] | null;
};

export type MenuResponse = {
  restaurant: Restaurant;
  items: Dish[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  message?: string | null;
};

export type CartItem = {
  item_id: number;
  dish_id: string;
  dish_name: string;
  veg_type: string;
  jain_friendly: boolean;
  spice_level: number;
  allergens: string[] | null;
  quantity: number;
  unit_price_paise: number;
  unit_price_rupees: number;
  line_total_paise: number;
  line_total_rupees: number;
  prep_minutes: number;
  is_available: boolean;
  is_safe: boolean;
  safety_warning: string | null;
};

export type Cart = {
  restaurant_id: string | null;
  restaurant_name: string | null;
  restaurant_is_open: boolean | null;
  items: CartItem[];
  item_count: number;
  subtotal_paise: number;
  subtotal_rupees: number;
  delivery_fee_paise: number;
  delivery_fee_rupees: number;
  gst_percent: number;
  gst_paise: number;
  gst_rupees: number;
  total_paise: number;
  total_rupees: number;
  free_delivery_applied: boolean;
  estimated_eta_minutes: number | null;
  requires_high_value_confirm: boolean;
  high_value_threshold_rupees: number;
  budget_warning: string | null;
  validation_warnings: string[];
};

async function apiRequest<T>(
  path: string,
  options: RequestInit = {},
  token?: string | null
): Promise<T> {
  const headers = new Headers(options.headers);
  headers.set("Content-Type", "application/json");

  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }

  const response = await fetch(`${API_BASE_URL}${path}`, {
    ...options,
    headers,
  });

  const data = await response.json().catch(() => ({}));

  if (!response.ok) {
    const detail = data.detail;
    const message = Array.isArray(detail)
      ? detail.map((item: { msg?: string }) => item.msg).join(", ")
      : typeof detail === "string"
        ? detail
        : `Request failed (${response.status})`;

    throw new Error(message);
  }

  return data as T;
}

export async function authenticate(
  endpoint: "signup" | "login",
  payload: Record<string, unknown>
): Promise<AuthResponse> {
  return apiRequest<AuthResponse>(`/auth/${endpoint}`, {
    method: "POST",
    body: JSON.stringify(payload),
  });
}

export async function searchRestaurants(
  filters: {
    city?: string;
    veg_only?: boolean;
    max_price?: number;
    q?: string;
  },
  token?: string | null
) {
  const params = new URLSearchParams({
    page: "1",
    page_size: "10",
    include_matching_dishes: "true",
  });

  if (filters.city) params.set("city", filters.city);
  if (filters.veg_only) params.set("veg_only", "true");
  if (filters.max_price) params.set("max_price", String(filters.max_price));
  if (filters.q) params.set("q", filters.q);

  return apiRequest<{
    items: Restaurant[];
    total: number;
    page: number;
    page_size: number;
    total_pages: number;
    message?: string | null;
  }>(`/restaurants?${params.toString()}`, {}, token);
}

export async function getRestaurantMenu(
  restaurantId: string,
  token?: string | null
) {
  return apiRequest<MenuResponse>(
    `/restaurants/${encodeURIComponent(restaurantId)}/menu?page=1&page_size=30`,
    {},
    token
  );
}

export async function getRecommendations(
  token: string,
  payload: {
    limit?: number;
    cuisine?: string;
    preferred_spice_level?: number;
    max_prep_minutes?: number;
  } = {}
) {
  return apiRequest<{
    items: Dish[];
    total: number;
    model_type: string;
    message?: string | null;
  }>(
    "/recommendations",
    {
      method: "POST",
      body: JSON.stringify({ limit: 8, ...payload }),
    },
    token
  );
}

export async function getCart(token: string) {
  return apiRequest<Cart>("/cart", {}, token);
}

export async function addCartItem(token: string, dishId: string) {
  return apiRequest<Cart>(
    "/cart/items",
    {
      method: "POST",
      body: JSON.stringify({
        dish_id: dishId,
        quantity: 1,
        mode: "add",
        replace_cart: false,
      }),
   
    },
    token
  );
}

export async function updateCartItem(
  token: string,
  itemId: number,
  quantity: number
) {
  return apiRequest<Cart>(
    `/cart/items/${itemId}`,
    {
      method: "PUT",
      body: JSON.stringify({ quantity }),
    },
    token
  );
}

export async function removeCartItem(token: string, itemId: number) {
  return apiRequest<Cart>(
    `/cart/items/${itemId}`,
    { method: "DELETE" },
    token
  );
}