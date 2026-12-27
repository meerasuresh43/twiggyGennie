import { useEffect, useState, type FormEvent } from "react";
import "./App.css";
import LoginPage from "./components/LoginPage";
import {
  addCartItem,
  getCart,
  getRecommendations,
  getRestaurantMenu,
  removeCartItem,
  searchRestaurants,
  updateCartItem,
  type AuthResponse,
  type Cart,
  type Dish,
  type Restaurant,
} from "./services/api";

type Message = {
  id: number;
  role: "user" | "assistant";
  text: string;
  activity?: string;
  restaurants?: Restaurant[];
  dishes?: Dish[];
};

const suggestions = [
  "Find vegetarian restaurants",
  "Show me food under ₹250",
  "Find restaurants near me",
  "Suggest something healthy",
];

function App() {
  const [authToken, setAuthToken] = useState<string | null>(
    () => sessionStorage.getItem("twiggy_access_token")
  );

  const [messages, setMessages] = useState<Message[]>([
    {
      id: 1,
      role: "assistant",
      text: "Hi! I'm Twiggy Genie 👋 I can search restaurants, explore menus, recommend dishes and help manage your cart. What would you like to eat today?",
    },
  ]);

  const [input, setInput] = useState("");
  const [activePage, setActivePage] = useState("Genie");
  const [loading, setLoading] = useState(false);
  const [cart, setCart] = useState<Cart | null>(null);
  const [cartLoading, setCartLoading] = useState(false);

  const userName = sessionStorage.getItem("twiggy_user_name") || "Guest User";
  const userEmail =
    sessionStorage.getItem("twiggy_user_email") || "Welcome to Twiggy";

  function handleAuthenticated(data: AuthResponse) {
    sessionStorage.setItem("twiggy_access_token", data.access_token);
    sessionStorage.setItem("twiggy_user_name", data.profile.full_name);
    sessionStorage.setItem("twiggy_user_email", data.profile.email);
    sessionStorage.setItem("twiggy_user_city", data.profile.city);
    setAuthToken(data.access_token);
  }

  useEffect(() => {
    if (!authToken) return;

    getCart(authToken)
      .then(setCart)
      .catch((error) => {
        console.error("Could not load cart:", error);
      });
  }, [authToken]);

  function addAssistantMessage(message: Omit<Message, "id" | "role">) {
    setMessages((previous) => [
      ...previous,
      {
        id: Date.now() + Math.random(),
        role: "assistant",
        ...message,
      },
    ]);
  }

  async function refreshCart() {
    if (!authToken) return;
    setCartLoading(true);

    try {
      const updatedCart = await getCart(authToken);
      setCart(updatedCart);
    } catch (error) {
      addAssistantMessage({
        text:
          error instanceof Error
            ? error.message
            : "Unable to refresh your cart.",
      });
    } finally {
      setCartLoading(false);
    }
  }

  async function handleViewMenu(restaurant: Restaurant) {
    if (!authToken) return;

    addAssistantMessage({
      text: `Opening the menu for ${restaurant.name}...`,
      activity: "GET /restaurants/{restaurant_id}/menu",
    });

    try {
      const menu = await getRestaurantMenu(restaurant.id, authToken);

      addAssistantMessage({
        text: `${menu.total} dishes found in ${menu.restaurant.name}. Choose a dish to add it to your cart.`,
        dishes: menu.items,
        activity: "Menu retrieved successfully",
      });
    } catch (error) {
      addAssistantMessage({
        text:
          error instanceof Error ? error.message : "Could not load the menu.",
      });
    }
  }

  async function handleAddToCart(dish: Dish) {
    if (!authToken) return;

    try {
      const updatedCart = await addCartItem(authToken, dish.id);
      setCart(updatedCart);

      addAssistantMessage({
        text: `${dish.name} added to your cart successfully.`,
        activity: "POST /cart/items",
      });
    } catch (error) {
      addAssistantMessage({
        text:
          error instanceof Error
            ? error.message
            : "Could not add this dish to your cart.",
      });
    }
  }

  async function handleRecommendations() {
    if (!authToken) return;

    addAssistantMessage({
      text: "Checking your food profile and finding suitable dishes...",
      activity: "POST /recommendations",
    });

    try {
      const result = await getRecommendations(authToken, { limit: 8 });

      addAssistantMessage({
        text:
          result.items.length > 0
            ? `I found ${result.total} recommendations based on your food preferences.`
            : "I couldn't find suitable recommendations right now. Try changing your preferences.",
        dishes: result.items,
        activity: `Recommendation model: ${result.model_type}`,
      });
    } catch (error) {
      addAssistantMessage({
        text:
          error instanceof Error
            ? error.message
            : "Recommendation service is unavailable.",
      });
    }
  }

  async function sendMessage(
    event?: FormEvent<HTMLFormElement>,
    suggestedText?: string
  ) {
    event?.preventDefault();

    const message = (suggestedText ?? input).trim();
    if (!message || !authToken || loading) return;

    setMessages((previous) => [
      ...previous,
      {
        id: Date.now(),
        role: "user",
        text: message,
      },
    ]);

    setInput("");
    setLoading(true);

    try {
      const lower = message.toLowerCase();

      const isRecommendation =
        lower.includes("recommend") ||
        lower.includes("suggest") ||
        lower.includes("healthy") ||
        lower.includes("best food") ||
        lower.includes("what should");

      if (isRecommendation) {
        await handleRecommendations();
        return;
      }

      const city = sessionStorage.getItem("twiggy_user_city") || undefined;
      const vegOnly =
        lower.includes("vegetarian") ||
        lower.includes("veg restaurant") ||
        lower.includes("jain");

      const priceMatch = lower.match(
        /(?:under|below|less than)\s*₹?\s*(\d+)/i
      );
      const maxPrice = priceMatch ? Number(priceMatch[1]) : undefined;

      const result = await searchRestaurants(
        {
          city,
          veg_only: vegOnly,
          max_price: maxPrice,
        },
        authToken
      );

      const filters: string[] = [];
      if (vegOnly) filters.push("vegetarian options");
      if (maxPrice) filters.push(`under ₹${maxPrice}`);
      if (city) filters.push(`in ${city}`);

      addAssistantMessage({
        text:
          result.items.length > 0
            ? `I found ${result.total} restaurants${filters.length ? " " + filters.join(", ") : ""}. Choose a restaurant to explore its menu.`
            : `No matching restaurants found${filters.length ? " " + filters.join(", ") : ""}. Try another search or remove a filter.`,
        restaurants: result.items,
        activity: "GET /restaurants",
      });
    } catch (error) {
      addAssistantMessage({
        text:
          error instanceof Error
            ? error.message
            : "Something went wrong while searching. Please try again.",
      });
    } finally {
      setLoading(false);
    }
  }

  async function changeQuantity(itemId: number, quantity: number) {
    if (!authToken) return;

    try {
      const updatedCart = await updateCartItem(
        authToken,
        itemId,
        quantity
      );
      setCart(updatedCart);
    } catch (error) {
      addAssistantMessage({
        text:
          error instanceof Error
            ? error.message
            : "Could not update cart quantity.",
      });
    }
  }

  async function handleRemoveItem(itemId: number) {
    if (!authToken) return;

    try {
      const updatedCart = await removeCartItem(authToken, itemId);
      setCart(updatedCart);
    } catch (error) {
      addAssistantMessage({
        text:
          error instanceof Error
            ? error.message
            : "Could not remove this item.",
      });
    }
  }

  if (!authToken) {
    return <LoginPage onAuthenticated={handleAuthenticated} />;
  }

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand">
          <div className="brand-logo">T</div>
          <div>
            <h2>Twiggy Genie</h2>
            <span>YOUR AI FOOD ASSISTANT</span>
          </div>
        </div>

        <div className="nav-section">
          <p className="nav-heading">WORKSPACE</p>

          {["Genie", "Explore Restaurants", "My Orders"].map((item) => (
            <button
              key={item}
              className={`nav-item ${activePage === item ? "active" : ""}`}
              onClick={() => setActivePage(item)}
            >
              <span className="nav-icon">
                {item === "Genie"
                  ? "✦"
                  : item === "Explore Restaurants"
                    ? "⌕"
                    : "▤"}
              </span>
              {item}
            </button>
          ))}
        </div>

        <div className="sidebar-bottom">
          <div className="help-card">
            <span>✦</span>
            <strong>Food made simple.</strong>
            <p>Tell Genie what you crave. Let AI help you discover.</p>
          </div>

          <div className="profile">
            <div className="avatar">{userName.charAt(0).toUpperCase()}</div>
            <div>
              <strong>{userName}</strong>
              <span>{userEmail}</span>
            </div>
          </div>
        </div>
      </aside>

      <main className="main-area">
        <header className="topbar">
          <div>
            <span className="breadcrumb">Workspace /</span>
            <strong>{activePage}</strong>
          </div>
          <div className="status">
            <span className="status-dot" />
            Genie workspace
          </div>
        </header>

        <div className="workspace">
          <section className="chat-section">
            <div className="chat-heading">
              <div>
                <div className="eyebrow">YOUR PERSONAL FOOD ASSISTANT</div>
                <h1>
                  What are you craving <span>today?</span>
                </h1>
                <p>Discover food, explore menus and plan your next meal.</p>
              </div>
              <div className="genie-icon">✦</div>
            </div>

            <div className="chat-messages">
              {messages.map((message) => (
                <div
                  key={message.id}
                  className={`message-row ${message.role}`}
                >
                  {message.role === "assistant" && (
                    <div className="message-avatar">T</div>
                  )}

                  <div className="message-content">
                    <span className="message-author">
                      {message.role === "assistant" ? "Twiggy Genie" : "You"}
                    </span>

                    <div className="message-bubble">{message.text}</div>

                    {message.activity && (
                      <div className="tool-activity">
                        <span className="status-dot" />
                        {message.activity}
                      </div>
                    )}

                    {message.restaurants?.map((restaurant) => (
                      <div className="result-card" key={restaurant.id}>
                        <div className="result-card-top">
                          <strong>{restaurant.name}</strong>
                          <span>
                            {restaurant.is_open ? "Open" : "Closed"}
                          </span>
                        </div>
                        <p>
                          {restaurant.cuisine} · {restaurant.city}
                        </p>
                        <div className="result-meta">
                          ⭐ {restaurant.rating.toFixed(1)}
                          {restaurant.min_price_rupees != null &&
                            ` · From ₹${restaurant.min_price_rupees}`}
                          {restaurant.estimated_eta_minutes != null &&
                            ` · ${restaurant.estimated_eta_minutes} min`}
                        </div>
                        <button
                          className="inline-action"
                          onClick={() => handleViewMenu(restaurant)}
                          disabled={!restaurant.is_open}
                        >
                          View menu →
                        </button>
                      </div>
                    ))}

                    {message.dishes?.map((dish) => (
                      <div className="dish-card" key={dish.id}>
                        <div>
                          <strong>{dish.name}</strong>
                          <p>
                            {dish.veg_type.toUpperCase()} · Spice{" "}
                            {dish.spice_level}/5 · {dish.prep_minutes} min
                          </p>
                          <span className="dish-price">
                            ₹{dish.price_rupees.toFixed(2)}
                          </span>
                          {dish.is_eligible_for_user === false && (
                            <p className="safety-warning">
                              {dish.eligibility_reason ||
                                "Not suitable for your profile"}
                            </p>
                          )}
                        </div>
                        <button
                          className="inline-action"
                          onClick={() => handleAddToCart(dish)}
                          disabled={
                            !dish.is_available ||
                            dish.is_eligible_for_user === false
                          }
                        >
                          Add +
                        </button>
                      </div>
                    ))}
                  </div>
                </div>
              ))}

              {loading && (
                <div className="loading-message">
                  <span className="status-dot" />
                  Twiggy is searching...
                </div>
              )}
            </div>

            <div className="suggestions">
              <span className="suggestion-label">TRY ASKING</span>
              <div className="suggestion-list">
                {suggestions.map((suggestion) => (
                  <button
                    key={suggestion}
                    onClick={() => void sendMessage(undefined, suggestion)}
                    disabled={loading}
                  >
                    {suggestion} <span>↗</span>
                  </button>
                ))}
              </div>
            </div>

            <form
              className="chat-input-area"
              onSubmit={(event) => void sendMessage(event)}
            >
              <input
                value={input}
                onChange={(event) => setInput(event.target.value)}
                placeholder="Ask Genie about restaurants or food..."
                aria-label="Message Twiggy Genie"
                disabled={loading}
              />
              <button type="submit" disabled={!input.trim() || loading}>
                {loading ? "Searching..." : "Send"} <span>➤</span>
              </button>
            </form>

            <p className="disclaimer">
              Twiggy Genie · Restaurant discovery and ordering assistant
            </p>
          </section>

          <aside className="cart-panel">
            <div className="cart-header">
              <div>
                <span className="eyebrow">YOUR SELECTION</span>
                <h2>
                  My Cart{" "}
                  <span className="cart-count">{cart?.item_count ?? 0}</span>
                </h2>
              </div>
              <div className="cart-icon">🛒</div>
            </div>

            {cartLoading && <p>Updating cart...</p>}

            {!cart || cart.items.length === 0 ? (
              <div className="cart-empty">
                <div className="empty-icon">🛒</div>
                <h3>Your cart is empty</h3>
                <p>
                  Explore restaurant menus and add your favourite dishes here.
                </p>
              </div>
            ) : (
              <div className="cart-items">
                <p className="cart-restaurant">{cart.restaurant_name}</p>

                {cart.items.map((item) => (
                  <div className="cart-line" key={item.item_id}>
                    <div className="cart-line-info">
                      <strong>{item.dish_name}</strong>
                      <span>
                        ₹{item.unit_price_rupees.toFixed(2)} each
                      </span>
                      {!item.is_safe && (
                        <span className="safety-warning">
                          {item.safety_warning || "Safety warning"}
                        </span>
                      )}
                    </div>

                    <div className="cart-controls">
                      <button
                        onClick={() =>
                          void changeQuantity(item.item_id, item.quantity - 1)
                        }
                        aria-label="Decrease quantity"
                      >
                        −
                      </button>
                      <span>{item.quantity}</span>
                      <button
                        onClick={() =>
                          void changeQuantity(item.item_id, item.quantity + 1)
                        }
                        aria-label="Increase quantity"
                      >
                        +
                      </button>
                    </div>

                    <button
                      className="remove-item"
                      onClick={() => void handleRemoveItem(item.item_id)}
                    >
                      Remove
                    </button>
                  </div>
                ))}
              </div>
            )}

            <div className="cart-footer">
              <div className="total-row">
                <span>Subtotal</span>
                <strong>₹{(cart?.subtotal_rupees ?? 0).toFixed(2)}</strong>
              </div>
              <div className="total-row">
                <span>Delivery fee</span>
                <strong>
                  ₹{(cart?.delivery_fee_rupees ?? 0).toFixed(2)}
                </strong>
              </div>
              <div className="total-row">
                <span>GST ({cart?.gst_percent ?? 0}%)</span>
                <strong>₹{(cart?.gst_rupees ?? 0).toFixed(2)}</strong>
              </div>
              <div className="grand-total">
                <span>Total</span>
                <strong>₹{(cart?.total_rupees ?? 0).toFixed(2)}</strong>
              </div>

              {cart?.budget_warning && (
                <p className="safety-warning">{cart.budget_warning}</p>
              )}

              <button className="checkout-button" disabled>
                Order preview — next step →
              </button>
              <p className="secure-note">
                Order confirmation will be required.
              </p>
              <button className="refresh-cart" onClick={() => void refreshCart()}>
                Refresh cart
              </button>
            </div>
          </aside>
        </div>
      </main>
    </div>
  );
}

export default App;