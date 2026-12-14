export interface PlannedPageSpec {
  id: string;
  title: string;
  subtitle: string;
  targetPhase: string;
  backendDependency: string;
  plannedCapabilities: string[];
  inputsAndOutputs: {
    inputs: string;
    outputs: string;
  };
}

export const PLANNED_PAGE_SPECS: Record<string, PlannedPageSpec> = {};
