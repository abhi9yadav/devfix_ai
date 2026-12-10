# DevFix Demo Repository (`sample-buggy-app`)

This bundled demo repository contains **intentional, harmless software bugs** across Python and TypeScript so you can test DevFix AI end-to-end in safe read-only mode.

## Expected Behavior

1. `calculate_discounted_price(price, discount_percent)` (`python_service/pricing.py`):
   - Rejects negative `price` or `discount_percent` outside `[0, 100]` by raising `ValueError`.
   - Returns `round(price * (1 - discount_percent / 100.0), 2)` (currently returns the discount amount instead of the discounted price!).
2. `paginate_items(items, page, page_size)` (`python_service/pricing.py`):
   - Returns the 1-indexed slice `items[(page - 1) * page_size : page * page_size]` without skipping elements at boundaries.
3. `parse_order_total(payload)` (`python_service/pricing.py`):
   - Safely handles missing or non-numeric `"total"` values instead of crashing with `KeyError`/`ValueError`.
4. `loadDisplayName(userId)` (`ts_service/userLoader.ts`):
   - Awaits `fetchUserProfile(userId)` and safely handles `null`/`undefined` user records.
