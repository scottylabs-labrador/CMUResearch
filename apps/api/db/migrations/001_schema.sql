-- CMU Research PostgreSQL schema
-- Creates 15 tables:
--   5 entities (user, research_opportunities, professors, colleges, departments)
--   3 used for auth (session, verification, account)
--   7 junction tables (saved_opportunities, opportunity_owners, opportunity_colleges, department_colleges, professor_colleges, opportunity_departments, professor_departments)
-- Run once on an empty database. Everything runs in one transaction, so a failure leaves nothing behind.

BEGIN;

-- Better Auth tables
-- Column names are quoted camelCase to match Better Auth's defaults.

CREATE TABLE public."user" (
  id              text PRIMARY KEY,
  name            text NOT NULL,
  email           text NOT NULL UNIQUE,
  "emailVerified" boolean NOT NULL DEFAULT false,
  image           text,
  "createdAt"     timestamptz NOT NULL DEFAULT now(),
  "updatedAt"     timestamptz NOT NULL DEFAULT now(),
  "andrewId"      text NOT NULL DEFAULT '',
  "firstName"     text NOT NULL DEFAULT '',
  "lastName"      text NOT NULL DEFAULT '',
  "class"         text NOT NULL DEFAULT '',
  affiliations    jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(affiliations) = 'array'),
  colleges        jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(colleges) = 'array'),
  departments     jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(departments) = 'array'),
  major           text NOT NULL DEFAULT ''
);

-- Andrew IDs are unique once set; empty values are allowed until the claim arrives
CREATE UNIQUE INDEX user_andrew_id_key ON public."user" ("andrewId") WHERE "andrewId" <> '';

CREATE TABLE public.session (
  id          text PRIMARY KEY,
  "userId"    text NOT NULL REFERENCES public."user"(id) ON DELETE CASCADE,
  token       text NOT NULL UNIQUE,
  "expiresAt" timestamptz NOT NULL,
  "ipAddress" text,
  "userAgent" text,
  "createdAt" timestamptz NOT NULL DEFAULT now(),
  "updatedAt" timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX session_user_idx ON public.session ("userId");
CREATE INDEX session_expiry_idx ON public.session ("expiresAt");

CREATE TABLE public.account (
  id                      text PRIMARY KEY,
  "userId"                text NOT NULL REFERENCES public."user"(id) ON DELETE CASCADE,
  "providerId"            text NOT NULL,
  "accountId"             text NOT NULL,
  "accessToken"           text,
  "refreshToken"          text,
  "idToken"               text,
  "accessTokenExpiresAt"  timestamptz,
  "refreshTokenExpiresAt" timestamptz,
  scope                   text,
  password                text,
  "createdAt"             timestamptz NOT NULL DEFAULT now(),
  "updatedAt"             timestamptz NOT NULL DEFAULT now(),
  UNIQUE ("providerId", "accountId")
);

CREATE INDEX account_user_idx ON public.account ("userId");

CREATE TABLE public.verification (
  id          text PRIMARY KEY,
  identifier  text NOT NULL,
  value       text NOT NULL,
  "expiresAt" timestamptz NOT NULL,
  "createdAt" timestamptz NOT NULL DEFAULT now(),
  "updatedAt" timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX verification_identifier_idx ON public.verification (identifier);
CREATE INDEX verification_expiry_idx ON public.verification ("expiresAt");

-- Catalogs

CREATE TABLE public.colleges (
  id   text PRIMARY KEY,
  name text NOT NULL CHECK (btrim(name) <> '')
);

CREATE UNIQUE INDEX colleges_name_key ON public.colleges (lower(btrim(name)));

CREATE TABLE public.departments (
  id   text PRIMARY KEY,
  name text NOT NULL CHECK (btrim(name) <> '')
);

CREATE UNIQUE INDEX departments_name_key ON public.departments (lower(btrim(name)));

-- Professors and postings

CREATE TABLE public.professors (
  id         text PRIMARY KEY,
  name       text NOT NULL,
  email      text,
  bio        jsonb NOT NULL DEFAULT '{}' CHECK (jsonb_typeof(bio) = 'object'),
  media      text[] NOT NULL DEFAULT '{}',
  positions  jsonb NOT NULL DEFAULT '[]' CHECK (jsonb_typeof(positions) = 'array'),
  tags       text[] NOT NULL DEFAULT '{}',
  user_id    text UNIQUE REFERENCES public."user"(id) ON DELETE SET NULL,
  source     text,
  source_key text,
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (source, source_key)
);

CREATE INDEX professors_email_idx ON public.professors (lower(email));
CREATE INDEX professors_email_local_idx ON public.professors (lower(split_part(email, '@', 1)));

CREATE TABLE public.research_opportunities (
  id                   text PRIMARY KEY,
  project_title        text NOT NULL,
  description          text NOT NULL DEFAULT '',
  desired_skill_level  text,
  pay_type             text NOT NULL DEFAULT 'unknown'
                       CHECK (pay_type IN ('paid', 'unpaid', 'credit', 'unknown')),
  position             text,
  prereqs              text[] NOT NULL DEFAULT '{}',
  relevant_links       text[] NOT NULL DEFAULT '{}',
  source               text,
  source_key           text,
  source_url           text,
  time_commitment      text,
  anticipated_end_date text,
  keywords             text[] NOT NULL DEFAULT '{}',
  visibility           text[] NOT NULL DEFAULT '{}',
  created_at           timestamptz NOT NULL DEFAULT now(),
  updated_at           timestamptz NOT NULL DEFAULT now(),
  UNIQUE (source, source_key)
);

CREATE INDEX opportunities_keywords_idx ON public.research_opportunities USING gin (keywords);
CREATE INDEX opportunities_created_at_idx ON public.research_opportunities (created_at DESC);

-- Intermediary tables
-- Each primary key is the pair of foreign keys; the second column gets its own index for reverse lookups.

CREATE TABLE public.opportunity_owners (
  opportunity_id text NOT NULL REFERENCES public.research_opportunities(id) ON DELETE CASCADE,
  professor_id   text NOT NULL REFERENCES public.professors(id) ON DELETE CASCADE,
  created_at     timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (opportunity_id, professor_id)
);

CREATE INDEX opportunity_owners_professor_idx ON public.opportunity_owners (professor_id);

CREATE TABLE public.saved_opportunities (
  user_id        text NOT NULL REFERENCES public."user"(id) ON DELETE CASCADE,
  opportunity_id text NOT NULL REFERENCES public.research_opportunities(id) ON DELETE CASCADE,
  saved_at       timestamptz NOT NULL DEFAULT now(),
  PRIMARY KEY (user_id, opportunity_id)
);

CREATE INDEX saved_opportunities_opportunity_idx ON public.saved_opportunities (opportunity_id);

CREATE TABLE public.department_colleges (
  department_id text NOT NULL REFERENCES public.departments(id) ON DELETE RESTRICT,
  college_id    text NOT NULL REFERENCES public.colleges(id) ON DELETE RESTRICT,
  PRIMARY KEY (department_id, college_id)
);

CREATE INDEX department_colleges_college_idx ON public.department_colleges (college_id);

CREATE TABLE public.professor_colleges (
  professor_id text NOT NULL REFERENCES public.professors(id) ON DELETE CASCADE,
  college_id   text NOT NULL REFERENCES public.colleges(id) ON DELETE RESTRICT,
  PRIMARY KEY (professor_id, college_id)
);

CREATE INDEX professor_colleges_college_idx ON public.professor_colleges (college_id);

CREATE TABLE public.professor_departments (
  professor_id  text NOT NULL REFERENCES public.professors(id) ON DELETE CASCADE,
  department_id text NOT NULL REFERENCES public.departments(id) ON DELETE RESTRICT,
  PRIMARY KEY (professor_id, department_id)
);

CREATE INDEX professor_departments_department_idx ON public.professor_departments (department_id);

CREATE TABLE public.opportunity_colleges (
  opportunity_id text NOT NULL REFERENCES public.research_opportunities(id) ON DELETE CASCADE,
  college_id     text NOT NULL REFERENCES public.colleges(id) ON DELETE RESTRICT,
  PRIMARY KEY (opportunity_id, college_id)
);

CREATE INDEX opportunity_colleges_college_idx ON public.opportunity_colleges (college_id);

CREATE TABLE public.opportunity_departments (
  opportunity_id text NOT NULL REFERENCES public.research_opportunities(id) ON DELETE CASCADE,
  department_id  text NOT NULL REFERENCES public.departments(id) ON DELETE RESTRICT,
  PRIMARY KEY (opportunity_id, department_id)
);

CREATE INDEX opportunity_departments_department_idx ON public.opportunity_departments (department_id);

COMMIT;