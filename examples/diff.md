### ❌ Есть новые падения

| | База | Сейчас |
|---|---:|---:|
| Тестов | 51 | 51 |
| Упало | 1 | 5 |
| Время | 7.71 с | 31.60 с |

#### ❌ Новые падения (4)

- `tests.test_orders::test_cancel_order` — OperationalError: could not connect to server at 10.0.9.249:5432 after 5 attempts
- `tests.test_orders::test_list_orders` — OperationalError: could not connect to server at 10.0.7.13:5432 after 4 attempts
- `tests.test_orders::test_order_details` — OperationalError: could not connect to server at 10.0.7.171:5432 after 5 attempts
- `tests.test_orders::test_refund_partial` — OperationalError: could not connect to server at 10.0.2.136:5432 after 4 attempts

#### ⚠️ По-прежнему падают (1)

- `tests.test_cart::test_total_with_tax` — AssertionError: expected total 1999.00 got 2099.00 (VAT 12% applied twice)

#### 🐢 Замедлились (5)

| Было | Стало | Тест |
|---:|---:|---|
| 116 мс | 5.39 с | `tests.test_orders::test_order_details` |
| 92 мс | 5.30 с | `tests.test_orders::test_list_orders` |
| 54 мс | 5.13 с | `tests.test_orders::test_cancel_order` |
| 9 мс | 5.01 с | `tests.test_orders::test_refund_partial` |
| 1.36 с | 4.67 с | `tests.test_search::test_typo_tolerance` |
