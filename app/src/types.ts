// Shape of data/listings.json written by the pipeline (schema_version 1).

export type ListingType = 'internship' | 'hackathon' | 'event';
export type Mode = 'onsite' | 'remote' | 'hybrid';
export type Domain = 'vlsi' | 'embedded' | 'edge_ai' | 'semiconductor_other';

export interface Listing {
  id: string;
  title: string;
  org: string | null;
  type: ListingType;
  location: string | null;
  mode: Mode | null;
  deadline: string | null; // YYYY-MM-DD
  stipend: string | null;
  link: string;
  summary: string;
  domain: Domain;
  relevance: number;
  source: string;
  first_seen: string; // ISO timestamp
  last_seen: string;
  is_new: boolean;
  checked_by: 'ai' | 'keyword';
}

export interface Snapshot {
  schema_version: number;
  generated_at: string | null;
  count: number;
  items: Listing[];
}

export interface UserState {
  saved: boolean;
  applied: boolean;
}

export type TypeFilter = 'all' | ListingType;
export type RegionFilter = 'all' | 'ncr' | 'remote' | 'india';
export type View = 'feed' | 'saved' | 'applied';
export type SortKey = 'relevance' | 'deadline' | 'newest';

export interface Filters {
  type: TypeFilter;
  region: RegionFilter;
  view: View;
  sort: SortKey;
  showUnverified: boolean;
}
