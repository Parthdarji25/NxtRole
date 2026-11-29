/** Rupees as the screens write them. The server works out every figure. */

export const LAKH = 100_000;

/** "₹19.5 L". */
export const lakh = (rupees: number) => `₹${Number((rupees / LAKH).toFixed(2))} L`;

/** "₹1,34,325". */
export const rupees = (amount: number) => `₹${amount.toLocaleString("en-IN")}`;
