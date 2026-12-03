# Ticket Drop — Low-Level Design

## 1. Overview

This document describes the internal architecture
of the Ticket Drop distributed system.

The design separates API routing, business logic,
data validation, authentication, database access,
and distributed queue management.

## 2. Class Diagram

The class diagram illustrates the Core components
and their dependencies on authentication, PostgreSQL,
and Redis.

```mermaid
classDiagram
    direction TB

    class DropsRouter {
        <<module>>
        +create_drop(data, user)
        +list_drops(city, status, date)
        +join_queue(drop_id, user)
        +get_queue_position(drop_id, user)
    }

    class DropService {
        <<module>>
        +get_drop_status(start_at, end_at, now)
        +validate_ticket_limit(existing, requested, limit)
        +validate_queue_join(status)
    }

    class DropStatus {
        <<enumeration>>
        SCHEDULED
        OPEN
        CLOSED
    }

    class DropsRepository {
        <<module>>
        +create_drop(data, created_by)
        +get_drop_by_id(drop_id)
        +list_drops(city, status, drop_date)
    }

    class QueueService {
        -redis_client
        +join_queue(drop_id, user_id) int
        +get_position(drop_id, user_id)
        +remove_user(drop_id, user_id) bool
        +get_queue_size(drop_id) int
    }

    class QueueAdmission {
        <<module functions>>
        +is_admitted(drop_id, user_id) bool
        +leave_queue(drop_id, user_id) bool
    }

    class DropCreate {
        +str title
        +str city
        +datetime starts_at
        +datetime ends_at
        +int max_per_user
        +list tiers
        +validate_drop()
    }

    class DropResponse {
        +int id
        +DropStatus status
        +int created_by
        +datetime created_at
        +list tiers
    }

    class TicketTierCreate {
        +str name
        +int price_cents
        +int total_qty
    }

    class TicketTierResponse {
        +int id
        +int drop_id
        +int available_qty
    }

    class AuthDependencies {
        <<module functions>>
        +current_user()
        +require_admin()
    }

    class PostgreSQL {
        <<database>>
        users
        drops
        ticket_tiers
        holds
        orders
        payments
    }

    class Redis {
        <<database>>
        Sorted Sets
        Sequence Counters
        Lua Script
    }

    DropsRouter ..> AuthDependencies
    DropsRouter ..> DropService
    DropsRouter ..> DropsRepository
    DropsRouter ..> QueueService
    DropsRouter ..> DropCreate
    DropsRouter ..> DropResponse

    DropService ..> DropStatus
    DropsRepository ..> DropService
    DropsRepository ..> PostgreSQL
    QueueService ..> Redis
    QueueAdmission ..> QueueService

    DropCreate "1" *-- "1..*" TicketTierCreate
    DropCreate <|-- DropResponse
    TicketTierCreate <|-- TicketTierResponse
    DropResponse ..> TicketTierResponse
    DropResponse ..> DropStatus
```
## 3. Component Responsibilities

| Component | Responsibility |
|---|---|
| drops_router.py | Handles HTTP requests, authorization dependencies, response models, and service errors. |
| drop_service.py | Implements drop lifecycle calculations and business validation rules. |
| drops_repo.py | Executes parameterized PostgreSQL queries and manages drop creation transactions. |
| queue_service.py | Implements atomic FIFO queue operations using Redis Sorted Sets and Lua scripting. |
| redis_client.py | Provides a shared Redis client with connection and socket timeouts. |
| schemas.py | Defines Pydantic request and response models and validates incoming data. |
| security.py | Provides JWT and password security functionality. |
| main.py | Initializes the FastAPI application and registers API routes. |
| db.py | Provides PostgreSQL database connections. |

## 4. Design Principles

### Separation of Concerns

API routing, business validation, database access, and queue management are implemented in separate modules. This improves maintainability and simplifies testing.

### Dependency Injection

FastAPI dependency injection provides authentication, authorization, and queue service dependencies. These dependencies can be replaced during isolated API testing.

### Atomic Queue Operations

Redis Lua scripting ensures that duplicate checking, sequence generation, queue insertion, and position calculation are executed atomically.

### Transactional Consistency

PostgreSQL is the authoritative source of ticket inventory. Reservation and purchase operations must use transactional concurrency controls to prevent overselling.

### Stateless Backend Replicas

Backend replicas do not maintain independent queue state. Shared PostgreSQL and Redis services allow requests to be processed by different replicas.

### Fail-Safe Behavior

Operations that depend on unavailable storage services must reject unsafe requests instead of returning inconsistent results.




## 5. Purchase Sequence Diagram

The following diagram describes the intended
ticket purchasing workflow, including queue
admission, transactional reservation, order
creation, payment, and reservation expiration.

```mermaid
sequenceDiagram
    autonumber

    actor U as User
    participant N as Nginx
    participant A as FastAPI Backend
    participant R as Redis
    participant P as PostgreSQL
    participant W as Expiration Worker

    U->>N: Join ticket queue (JWT)
    N->>A: Forward request
    A->>P: Validate user and drop status
    P-->>A: Drop is open
    A->>R: Atomic FIFO join (Lua)
    R-->>A: Queue position
    A-->>N: 200 OK
    N-->>U: Queue position

    loop Position polling
        U->>N: Get queue position
        N->>A: Forward request
        A->>R: Get current position
        R-->>A: Position
        A-->>N: Position response
        N-->>U: Current position
    end

    U->>N: Request ticket reservation
    N->>A: Forward request
    A->>R: Check admission window
    R-->>A: Admission result

    alt User is admitted
        A->>P: Begin transaction
        A->>P: Lock and validate inventory
        A->>P: Validate per-user ticket limit

        alt Tickets available and limit valid
            A->>P: Create hold and reduce inventory
            A->>P: Commit transaction
            P-->>A: Reservation confirmed
            A->>R: Remove user from queue
            A-->>N: Reservation response
            N-->>U: Hold valid for 5 minutes

            alt Purchase completed before expiration
                U->>N: Create order
                N->>A: Forward request
                A->>P: Validate hold and create order
                P-->>A: Order created
                A-->>N: Order response
                N-->>U: Order details

                U->>N: Submit payment
                N->>A: Forward request
                A->>P: Validate and record payment
                P-->>A: Transaction committed
                A-->>N: Payment confirmation
                N-->>U: Purchase completed

            else Reservation expires
                W->>P: Find expired reservations
                W->>P: Release inventory transactionally
                P-->>W: Inventory restored
            end

        else Insufficient inventory or invalid limit
            A->>P: Rollback transaction
            A-->>N: Reservation rejected
            N-->>U: Purchase unavailable
        end

    else User is not admitted
        A-->>N: Reservation rejected
        N-->>U: Wait in queue
    end
```
