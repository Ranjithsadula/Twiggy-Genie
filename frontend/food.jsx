import React from "react";
const tiles = {
  "Mysore Masala Dosa": 45,
  "Chettinad Chicken": 24,
  "Rava Upma": 25,
  "Idli Sambar": 6,
  "Medu Vada": 7,
  "Masala Dosa": 5,
  "Lemon Rice": 8,
  "Veg Manchurian": 9,
  "Kung Pao Chicken": 26,
  "Chilli Paneer": 27,
  "Schezwan Fried Rice": 10,
  "Egg Fried Rice": 28,
  "Veg Hakka Noodles": 11,
  "Paneer Biryani": 2,
  "Egg Biryani": 3,
  "Veg Dum Biryani": 0,
  "Mutton Biryani": 4,
  "Hyderabadi Chicken Biryani": 1,
  "Pav Bhaji": 12,
  "Vada Pav": 13,
  "Pani Puri": 14,
  Dabeli: 29,
  "Bhel Puri": 30,
  "Chicken Kathi Roll": 15,
  "Sprouts Chaat": 31,
  "Paneer Tikka Salad": 32,
  "Millet Khichdi": 33,
  "Grilled Chicken Bowl": 17,
  "Quinoa Salad": 16,
  Rasmalai: 34,
  "Fruit Custard": 35,
  "Peanut Chikki": 36,
  "Gulab Jamun": 18,
  "Chocolate Brownie": 19,
  "Jeera Rice": 37,
  "Chole Bhature": 38,
  "Dal Makhani": 39,
  "Aloo Paratha": 40,
  "Rogan Josh": 41,
  "Butter Chicken": 20,
  "Paneer Butter Masala": 21,
  "Kadai Paneer": 42,
  "Veg Thali": 22,
  "Fish Fry": 43,
  "Crab Masala": 44,
  "Prawn Curry": 23,
};
const cuisine = {
  Biryani: 0,
  Healthy: 16,
  Desserts: 18,
  Chinese: 11,
  "North Indian": 22,
  "South Indian": 5,
  "Street Food": 14,
  Seafood: 23,
};
export function Photo({ name = "", index }) {
  const id = index ?? tiles[name.split(" (")[0]] ?? cuisine[name] ?? 47;
  return (
    <span
      className={"photo " + (id >= 24 ? "second" : "")}
      aria-hidden="true"
      style={{
        backgroundPosition:
          (id % 6) * 20 + "% " + (Math.floor((id % 24) / 6) * 100) / 3 + "%",
      }}
    />
  );
}
export function Picks({ message, active, send }) {
  const parts = message.suggestions;
  if (message.kind !== "suggest" || !parts?.length) return message.text;
  return (
    <>
      <strong>Which dish should I add?</strong>
      <div className="picks">
        {parts.map(
          ({ name, price, eta_minutes: time, restaurant, veg_type }, i) => (
            <div className="pick" key={i}>
              <div className="cover">
                <Photo name={name} />
              </div>
              <strong>{name}</strong>
              <small className="vendor">
                {restaurant} · {veg_type}
              </small>
              <small>
                ₹{price} · {time} min
              </small>
              {active && (
                <button
                  onClick={() => send("add " + ["first", "second", "third"][i])}
                >
                  + Add
                </button>
              )}
            </div>
          ),
        )}
      </div>
    </>
  );
}
