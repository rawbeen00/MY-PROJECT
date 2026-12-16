import { calcTotals } from "./calc";

describe("calcTotals", () => {
  it("calculates VAT on the total after discount", () => {
    const totals = calcTotals([
      { qty: 2, unit_price: 500, vat_percent: 5 },
    ], 100);

    expect(totals).toEqual({
      total: 1000,
      discount_total: 100,
      gross_total: 900,
      vat_total: 45,
      net_total: 945,
    });
  });

  it("allocates discount proportionally across rows with different VAT rates", () => {
    const totals = calcTotals([
      { qty: 1, unit_price: 1000, vat_percent: 5 },
      { qty: 1, unit_price: 500, vat_percent: 0 },
    ], 150);

    expect(totals).toEqual({
      total: 1500,
      discount_total: 150,
      gross_total: 1350,
      vat_total: 45,
      net_total: 1395,
    });
  });

  it("caps the discount at the total", () => {
    const totals = calcTotals([
      { qty: 1, unit_price: 100, vat_percent: 5 },
    ], 200);

    expect(totals).toEqual({
      total: 100,
      discount_total: 100,
      gross_total: 0,
      vat_total: 0,
      net_total: 0,
    });
  });
});
