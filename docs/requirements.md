# Ticket Drop — System Requirements and Load Estimation

## 1. Problem Statement

Popular ticket sales can generate a large number of simultaneous requests within a short period. Traditional ticket purchasing systems may experience server overload, duplicate purchases, unfair ticket allocation, and inconsistent inventory.

Ticket Drop is a distributed ticket reservation and purchasing system designed to manage high-demand ticket sales through a centralized FIFO queue, controlled admission, transactional inventory management, and multiple backend replicas.

The main objective is to provide fair access to tickets while maintaining data consistency and preventing overselling.

## 2. Functional Requirements

| ID | Requirement | Acceptance Criteria |
|---|---|---|
| FR-01 | User Authentication | Users can register, log in, and access protected endpoints using JWT tokens. |
| FR-02 | Role-Based Access Control | Only administrators can create ticket drops. Unauthorized operations are rejected. |
| FR-03 | Drop Management | Administrators can create drops with a title, city, sale period, ticket categories, prices, quantities, and purchase limits. |
| FR-04 | Drop Discovery | Users can retrieve available drops and filter them by city, date, and status. |
| FR-05 | Drop Lifecycle | The system supports scheduled, open, and closed drop states. Only open drops accept new queue participants. |
| FR-06 | FIFO Queue | Users joining a drop receive a queue position based on the order in which Redis processes their requests. |
| FR-07 | Duplicate Queue Prevention | Repeated join requests do not create duplicate queue entries for the same user and drop. |
| FR-08 | Controlled Admission | Only users within the configured admission window can proceed to ticket reservation. The default window contains 20 users. |
| FR-09 | Queue Position Tracking | Authenticated users can retrieve their current queue position. |
| FR-10 | Ticket Purchase Limit | The system must prevent users from exceeding the configured ticket limit for each drop. |
| FR-11 | Temporary Reservation | Tickets can be temporarily reserved for five minutes. Expired reservations must release inventory. |
| FR-12 | Order and Payment Processing | The system must support order creation and payment processing without duplicate successful transactions. |
| FR-13 | Health Monitoring | Backend replicas must expose a health endpoint for availability monitoring. |

## 3. Non-Functional Requirements

The following requirements define measurable engineering targets. They must be validated through integration testing and performance benchmarks.

| ID | Category | Requirement | Verification Method |
|---|---|---|---|
| NFR-01 | Consistency | Zero oversold tickets during concurrent reservation requests. | Concurrent purchase test |
| NFR-02 | Performance | Reservation endpoint p95 response time below 600 ms at ~100 requests per second with 50 concurrent users (measured on a single developer laptop with all services in Docker: p95 = 507 ms, median = 154 ms). | Load testing (`reports/benchmark_2026-12-04_final.txt`) |
| NFR-03 | Throughput | Sustain ~100 requests per second for 45 seconds with zero server errors (measured: 106 RPS, 0 of 7,504 requests failed, exactly 10 of 10 seats sold). | Performance benchmark (`reports/benchmark_2026-12-04_final.txt`) |
| NFR-04 | Fault Tolerance | Failure of one backend replica must not cause loss of committed database transactions while PostgreSQL remains available. | Replica failure test |
| NFR-05 | Security | Protected endpoints must reject unauthorized requests, and administrative operations must enforce RBAC. | Authentication and authorization tests |
| NFR-06 | Reservation Expiration | Expired reservations must be released within 300 ± 10 seconds of creation under normal operating conditions. | Worker timing test |
| NFR-07 | Queue Integrity | Zero duplicate queue entries during 100 concurrent repeated join requests from the same user. | Redis concurrency test |
| NFR-08 | Failure Handling | Reservation operations must fail safely with HTTP 503 when a required database or queue service is unavailable. | Dependency failure test |
| NFR-09 | Horizontal Scalability | At least two backend replicas must share the same PostgreSQL database and Redis queue. | Deployment verification |
| NFR-10 | API Documentation | All application endpoints must be documented through OpenAPI, including request schemas and relevant response codes. | OpenAPI inspection |

## 4. Load Estimation

### 4.1 Workload Assumptions

Ticket Drop is designed as a small-scale distributed system prototype. The following values represent an assumed high-demand ticket sale scenario rather than measured production traffic.

| Parameter | Estimated Value |
|---|---:|
| Registered users | 10,000 |
| Active users during a ticket drop | 2,000 |
| Concurrent queue participants | 1,000 |
| Tickets available per major drop | 500 |
| Average tickets per successful order | 2 |
| Queue position polling interval | 10 seconds |
| Backend replicas | 2 |
| Admission window | 20 users |
| Reservation duration | 300 seconds |

### 4.2 Peak Request Rate

Assume that 1,000 users join the queue during the first 10 seconds of a ticket sale.

Queue join rate:

1,000 / 10 = 100 requests per second.

If 1,000 queued users check their position every 10 seconds:

1,000 / 10 = 100 requests per second.

Estimated combined peak queue traffic:

100 + 100 = 200 requests per second.

With two backend replicas and approximately balanced traffic:

200 / 2 = 100 requests per second per replica.

This estimate excludes additional authentication, reservation, order, and payment requests. A mixed-workload benchmark should evaluate their impact separately.

Measured capacity of the current deployment (2 backend replicas on one developer laptop) is ~106 RPS for the reservation endpoint, so the estimated 200 RPS peak would need more backend replicas or stronger hardware. The main bottleneck is the row lock on the hot `ticket_tiers` row: all buyers of one tier are serialized by design (consistency over latency, see `docs/cap-pacelc.md`).

### 4.3 Estimated Request Distribution

| Operation | Estimated Peak RPS |
|---|---:|
| Queue joining | 100 |
| Queue position polling | 100 |
| Total queue traffic | 200 |

### 4.4 Storage Estimation

The following estimates represent approximate logical application data sizes.

| Data Type | Estimated Records | Average Record Size | Estimated Storage |
|---|---:|---:|---:|
| Users | 10,000 | 300 bytes | 3 MB |
| Drops | 100 | 500 bytes | 0.05 MB |
| Ticket tiers | 300 | 200 bytes | 0.06 MB |
| Reservations | 50,000 | 200 bytes | 10 MB |
| Orders | 25,000 | 200 bytes | 5 MB |
| Payments | 25,000 | 200 bytes | 5 MB |
| Idempotency records | 50,000 | 500 bytes | 25 MB |
| **Total** | | | **48.11 MB** |

Actual PostgreSQL disk usage will be higher because of indexes, row overhead, transaction logs, and database maintenance.

A provisional allocation of 1 GB for PostgreSQL provides additional capacity for prototype testing and future growth.

### 4.5 Redis Memory Estimation

Assuming 1,000 queue participants and an approximate memory budget of 200 bytes per participant:

1,000 × 200 = 200,000 bytes ≈ 0.2 MB.

For 10 simultaneous queues of similar size:

10 × 0.2 MB = 2 MB.

Actual Redis memory consumption depends on sorted-set encoding, key lengths, allocator overhead, and server configuration. It should be measured during integration testing.

## 5. Architectural Decisions

### 5.1 Redis FIFO Queue

Redis Sorted Sets are used to maintain queue positions. Each participant receives a monotonically increasing sequence number.

A Lua script performs duplicate checking, sequence generation, insertion, and position calculation atomically.

This prevents concurrent requests from creating duplicate queue entries and ensures consistent queue ordering across backend replicas.

### 5.2 PostgreSQL as the Source of Truth

PostgreSQL stores users, drops, ticket inventory, reservations, orders, payments, and idempotency records.

Inventory and financial operations require transactional consistency. Database transactions and concurrency controls must prevent overselling and conflicting purchases.

### 5.3 Horizontal Scaling

Two stateless FastAPI backend replicas operate behind an Nginx load balancer.

Both replicas share PostgreSQL and Redis, allowing requests from the same user to be processed by different backend instances.

### 5.4 Consistency and Availability

Ticket reservation prioritizes consistency over availability when the authoritative database is unavailable.

The system must reject unsafe purchase operations rather than risk inconsistent inventory or overselling.

The prototype uses single PostgreSQL and Redis instances. Therefore, backend replication does not provide complete database or queue high availability.

### 5.5 Controlled Admission

The admission window limits which queue participants are eligible to reserve tickets.

The default admission window is 20 users and can be configured through an environment variable.

Users leave the queue after a successful reservation transaction.

## 6. Known Limitations

- PostgreSQL and Redis are single points of failure.
- The reservation endpoint checks the sales window (`starts_at`..`ends_at`) from database time, so no background job is needed to open drops; a manual `closed` status set by an admin always wins.
- Inactive users at the front of the queue may delay other participants.
- The admission window controls eligibility, not the exact number of concurrent reservation transactions.
- Measured throughput (~106 RPS) comes from a single developer laptop; production capacity would require more replicas and dedicated hardware.
- Load and storage values in section 4 are estimates; measured benchmark results are stored in `reports/`.

## 7. Conclusion

Ticket Drop addresses the challenges of high-demand ticket sales through FIFO queue management, controlled admission, transactional inventory operations, and horizontally replicated backend services.

The proposed architecture prioritizes fair access, data consistency, and safe failure handling. The load test confirmed zero server errors and no overselling under concurrent load (10 of 10 seats sold, 0 of 7,504 requests failed).