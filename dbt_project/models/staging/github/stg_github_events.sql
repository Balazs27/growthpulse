with source as (

    select * from {{ source('github', 'github_events') }}

),

renamed as (

    select
        cast(event_id as number(38, 0)) as event_id,
        cast(type as varchar) as event_type,
        cast(actor_login as varchar) as actor_login,
        cast(actor_id as number(38, 0)) as actor_id,
        cast(repo_name as varchar) as repo_name,
        cast(org_login as varchar) as org_login,
        cast(created_at as timestamp_tz) as event_created_at,
        to_date(created_at) as event_date,
        cast(action as varchar) as event_action,
        try_parse_json(payload_json) as payload,
        try_parse_json(raw_json) as raw_event
    from source

)

select * from renamed
