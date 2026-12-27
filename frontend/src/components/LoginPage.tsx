
import { useState, type FormEvent } from "react";
import { authenticate, type AuthResponse } from "../services/api";
import "./LoginPage.css";

type Props = {
  onAuthenticated: (data: AuthResponse) => void;
};

function LoginPage({ onAuthenticated }: Props) {
  const [mode, setMode] = useState<"login" | "signup">("login");
  const [fullName, setFullName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [city, setCity] = useState("Salem");
  const [diet, setDiet] = useState("veg");
  const [allergens, setAllergens] = useState("");
  const [budget, setBudget] = useState("");
  const [address, setAddress] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setError("");

    if (mode === "signup" && password.length < 8) {
      setError("Password must contain at least 8 characters.");
      return;
    }

    const payload =
      mode === "login"
        ? { email, password }
        : {
            full_name: fullName,
            email,
            password,
            city,
            diet,
            allergens: allergens
              .split(",")
              .map((item) => item.trim())
              .filter(Boolean),
            max_budget_rupees: budget ? Number(budget) : null,
            delivery_address: address,
          };

    try {
      setLoading(true);
      const result = await authenticate(mode, payload);
      onAuthenticated(result);
    } catch (err) {
      setError(
        err instanceof Error ? err.message : "Something went wrong."
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="auth-page">
      <section className="auth-brand-panel">
        <div className="auth-brand">
          <div className="auth-logo">T</div>
          <span>Twiggy Genie</span>
        </div>

        <div className="brand-message">
          <span className="auth-eyebrow">YOUR PERSONAL FOOD ASSISTANT</span>
          <h1>Good food.<br /><span>Good mood.</span><br />Powered by Genie.</h1>
          <p>
            Discover restaurants, explore menus and make food ordering
            simpler with your AI food assistant.
          </p>
          <div className="brand-decoration">✦</div>
        </div>

        <span className="brand-footer">DISCOVER · DECIDE · DELIGHT</span>
      </section>

      <section className="auth-form-panel">
        <div className="auth-form-wrap">
          <div className="mobile-brand">✦ Twiggy Genie</div>

          <span className="auth-eyebrow">
            {mode === "login" ? "WELCOME BACK" : "GET STARTED"}
          </span>

          <h2>
            {mode === "login" ? "Welcome back!" : "Create your account"}
          </h2>

          <p className="auth-subtitle">
            {mode === "login"
              ? "Sign in to continue your food journey."
              : "A few details to personalise your food experience."}
          </p>

          <div className="auth-tabs">
            <button
              type="button"
              className={mode === "login" ? "selected" : ""}
              onClick={() => {
                setMode("login");
                setError("");
              }}
            >
              Login
            </button>
            <button
              type="button"
              className={mode === "signup" ? "selected" : ""}
              onClick={() => {
                setMode("signup");
                setError("");
              }}
            >
              Sign up
            </button>
          </div>

          <form onSubmit={handleSubmit} className="auth-form">
            {mode === "signup" && (
              <>
                <label>
                  Full name
                  <input
                    value={fullName}
                    onChange={(e) => setFullName(e.target.value)}
                    placeholder="Enter your full name"
                    minLength={2}
                    maxLength={150}
                    required
                  />
                </label>
              </>
            )}

            <label>
              Email address
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                placeholder="you@example.com"
                required
              />
            </label>

            <label>
              Password
              <input
                type="password"
                value={password}
                onChange={(e) => setPassword(e.target.value)}
                placeholder="Enter your password"
                minLength={mode === "signup" ? 8 : 1}
                maxLength={128}
                required
              />
            </label>

            {mode === "signup" && (
              <>
                <div className="auth-field-row">
                  <label>
                    City
                    <input
                      value={city}
                      onChange={(e) => setCity(e.target.value)}
                      minLength={2}
                      maxLength={80}
                      required
                    />
                  </label>

                  <label>
                    Food preference
                    <select
                      value={diet}
                      onChange={(e) => setDiet(e.target.value)}
                    >
                      <option value="veg">Vegetarian</option>
                      <option value="egg">Eggetarian</option>
                      <option value="nonveg">Non-vegetarian</option>
                      <option value="jain">Jain</option>
                    </select>
                  </label>
                </div>

                <label>
                  Allergens <span className="optional">(optional)</span>
                  <input
                    value={allergens}
                    onChange={(e) => setAllergens(e.target.value)}
                    placeholder="Peanuts, milk, gluten..."
                  />
                  <small>Separate multiple allergens with commas.</small>
                </label>

                <label>
                  Maximum food budget (₹) <span className="optional">(optional)</span>
                  <input
                    type="number"
                    min="0"
                    max="100000"
                    step="1"
                    value={budget}
                    onChange={(e) => setBudget(e.target.value)}
                    placeholder="e.g. 250"
                  />
                </label>

                <label>
                  Delivery address <span className="optional">(optional)</span>
                  <textarea
                    value={address}
                    onChange={(e) => setAddress(e.target.value)}
                    placeholder="Enter your delivery address"
                    maxLength={500}
                    rows={2}
                  />
                </label>
              </>
            )}

            {error && <div className="auth-error">{error}</div>}

            <button className="auth-submit" type="submit" disabled={loading}>
              {loading
                ? "Please wait..."
                : mode === "login"
                  ? "Login to Twiggy Genie →"
                  : "Create account →"}
            </button>
          </form>

          <p className="auth-switch">
            {mode === "login"
              ? "New to Twiggy Genie? "
              : "Already have an account? "}
            <button
              type="button"
              onClick={() => {
                setMode(mode === "login" ? "signup" : "login");
                setError("");
              }}
            >
              {mode === "login" ? "Create an account" : "Login"}
            </button>
          </p>

          <p className="auth-privacy">
            Your food preferences help us personalise your experience.
          </p>
        </div>
      </section>
    </main>
  );
}

export default LoginPage;
