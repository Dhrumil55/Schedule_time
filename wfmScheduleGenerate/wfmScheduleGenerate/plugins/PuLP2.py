#!/usr/bin/env python3
#
# TODO:
# Developed circa 2023-01-10


import pandas as pd
import os, sys, json
from pulp import *
import pulp.apis
from typing import *
import sys, os
sys.path.append(os.path.join(os.path.dirname(__file__), '.', 'lib'))
sys.path.append(os.path.join(os.path.dirname(__file__), '.', 'src'))

from lib.SchedulerAlgorithmInterface import ISchedulerAlgorithm, log_message, DEBUGMODE
from src.constraint_constructor import WorkTime, ConstraintConstructor

#DATALOCATION = 'payloads'
# SCHEDULED_AGENT_SHIFTS_FILE_CSV = DATALOCATION + '/' + 'scheduled_agent_shifts.csv'
# SCHEDULED_AGENT_SHIFTS_FILE_JSON = DATALOCATION + '/' + 'scheduled_agent_shifts.json'
# SCHEDULED_AGENT_TASKS_FILE = DATALOCATION + '/' + 'scheduled_agent_tasks.json'
# SCHEDULED_AGENT_TASKS_FILE_CSV = DATALOCATION + '/' + 'scheduled_agent_tasks.csv'

# reduce verbosity
pulp.apis.LpSolverDefault.msg = False

# utilities
def pretty(d, indent=0):
    ''' use for debugging dict's '''
    for key, value in d.items():
        print('\t' * indent + str(key))
        if isinstance(value, dict):
            pretty(value, indent+1)
        else:
            print('\t' * (indent+1) + str(value))

# algorithm's properties


class PuLP2( ISchedulerAlgorithm ):   # implements the SchedulerAlgorithmInterface

    name = 'PuLP2'
    description = '2nd implementation of scheduler algorithm using  PuLP linear programming algorithm'

    def __init__( self ):

        super().__init__()
        self.status2string_map = {
            1,  "Optimal",
            0,  "Not Solved",
            -1, "Infeasible",
            -2, "Unbounded",
            -3, "Undefined"
        }
        self._LpProb2_problem = {}
        self._LpProb2_problem_variables = {}
        self._variables_LpProb2_mapping = {}
        self.shift_agent_map = None
        self.agent_availability_map = None

        # log some traceability details to aid in log analytics to understand user behavior
        log_message( "info", "product: WFM" )
        log_message( "info", "UC36: Generate a schedule for a single workgroup's agents" )
        log_message( "info", "R003: Scheduler algorithm & service: PuLP2 algorithm" )
        log_message( "info", f"PuLP module version is {pulp.__version__}" )


    # ========== algorithm-specific functions =====================


    def _compute_agents_per_shift( self ) :
        """This function returns a forecasted number of agent's for each shift
        
        Returns:
        list[int]: list of integers number of agents predicted by the forecast for each shift.
                     The size of the list is the number of shifts.
        """      
        agents_per_shift = []
        for s, (shift_name, schedule_details) in enumerate(self.schedule_days.items()):
            max_predicted_agents_in_shift = schedule_details['max_predicted_shift_agents']
            shift_agents_num = len(self.shift_agent_map[s]['available_agents']) + len(self.shift_agent_map[s]['partially_available_agents'])
            if max_predicted_agents_in_shift == 0:
                # if agents from forecast = 0, then assign the staff required from rules (if exist)
                max_predicted_agents_in_shift = self._get_max_agents_from_staff_required_rule()
            if max_predicted_agents_in_shift > shift_agents_num:
                adjusted_agents_per_shift = shift_agents_num
                message = f'Agents required from forecast exceeds the number of agents from workplan.'
                error_key = "shift_insufficient_agent_error"
                self.set_shift_error_messages(shift_name, error_key, message)
            else:
                adjusted_agents_per_shift = max_predicted_agents_in_shift
            agents_per_shift.append(adjusted_agents_per_shift)
        return agents_per_shift
    
    def _compute_agents_per_shift_intervals(self, shift_name):
        shift_intervals = self.schedule_days[shift_name]['intervals']
        agents_on_shift_by_interval = [interval[2] for interval in shift_intervals]
        return agents_on_shift_by_interval

    def _get_max_agents_from_staff_required_rule(self) -> int:
        """
        If agents required from forecast greater than 0 and 
        staff required from rules greater than 0, then 
        we have to increase the maximum amout of agents
        required per shift by adding +1 agent to staff required. 
        This allows to have an additional agent to provide 
        the minimum number of staff needed during the break period.
        """
        staff_required = 0
        if 'staff_required' in self.rules_indexed:
            
            if 'min' in self.rules_indexed['staff_required']:
                staff_required = max([int(x['value']) for x in self.rules_indexed['staff_required']['min']])
            elif 'max' in self.rules_indexed['staff_required']:
                staff_required = max([int(x['value']) for x in self.rules_indexed['staff_required']['max']])
        return staff_required
    
    def _agent_shift_scheduling(self, var: dict ) -> dict:
        '''
          schedule agents as to whether working (W) or home (H)
        '''

        agents_tokens = self.get_agents_tokens()
        schedule = pd.DataFrame(data=None, index = agents_tokens, columns = self.shift_names)
        shift = 0
        previous_agent = 0
        for k, val in var.items():
            agent = k[0]
            if agent != previous_agent:
                previous_agent = agent
                shift = 0
            if int(value(val)) == 1:     # v is a dataframe, NOT a LpVariable!
                schedule.iloc[agent][shift] = self._get_symbol_working()
            else:
                schedule.iloc[agent][shift] = self._get_symbol_off_work()
            shift += 1

        return schedule

    def _inspect_lpvar( self, lpvar: pulp.LpVariable ) -> None:
        log_message( "debug", f"type(lpvar)={type(lpvar)}" )
        log_message( "debug", f"\n\nhere19f: inspecting ..." )
        for k, v in lpvar.items():
            p, n = k[0], k[1]
            log_message( "debug", f"({p},{n}): {v.varValue} " )
    
    def _agent_tasks_scheduling(self, variables, period_names, 
        agents) -> pd.DataFrame:
        '''
        For a given shift, collect the solved tasks per agent on the shift.
        Translate the algorithm's vectors into matrix with symbols
        previously agent_scheduling2() in AshayScriptCleaning.py)
        All parameters are of type pulp.LpProblem
        schedule agents as to which activity type and when, at 15-min resolution
        '''
        agents_tokens = [x['token'] for x in agents]
        schedule = pd.DataFrame(data=None, index=period_names, columns=agents_tokens)
        schedule_last_row = len(period_names)

         # collect the set of scheduled tasks
        current_index = 0
        # cycle thru time-intervals/periodcs and number of agents n:
        for task_symb, task_variable in variables.items():
            for k, pulp_var in task_variable.items():
                p, n = k[0], k[1]
                current_index = p#*2 # to make the periods 32, and not 16.. because, 8 hrs = 32 periods of 15 mins each
                if current_index >= schedule_last_row:
                    break
                if pulp_var.varValue == 1:
                    schedule.iloc[current_index][n] = task_symb
        schedule.fillna(self._get_symbol_onqueue(), inplace=True)
        log_message( "debug", f"here20j: schedule=\n{schedule}" )
        return schedule
    
    def _agent_tasks_scheduling_with_tasks_ids(self, shift_name: str, schedule: pd.DataFrame) -> pd.DataFrame:
        """
        Convert schedule table with tasks' tokens
        to have appropriate task ids instead
        """
        shift = self.schedule_days[shift_name]
        shift_start_time = self._strip_date_from_datetime_str(shift['start'])
        shift_end_time = self._strip_date_from_datetime_str(shift['end'])
        key = f"{shift['dow']}/{shift_start_time}/{shift_end_time}"
        interval_length = self.get_interval_length()
        task_details = self.workplan_tasks_details[key]
        random_token_to_task_id = {task['task_token']: task_id for task_id, task in task_details.items()}

        task_id_map = {}

        # Create a map where key is a task with appropriate time slots (for example M/12:15:00/12:30:00) 
        # given from workplan and value is a task id.
        # The onqueue task has to cover all intervals. If there are gaps in workplan that are not covered
        # by onqueue task, then fill these gaps with random onqueue task from workplan. 
        # Same scenario if solution is infeasible. Then any task could be placed in a wrong time slot, 
        # in this case pick random task id for that task 
        for task_id, tasks_meta in task_details.items():
            task_token = tasks_meta['task_token']
            for time_slot in tasks_meta['time_slots']:
                earliest_time = time_slot['earliest_time']
                latest_time = time_slot['latest_time']
                task_intervals = self._create_intervals_from_range(earliest_time, latest_time, interval_length)
                for interval in task_intervals:
                    key = f"{task_token}/{interval[0]}/{interval[1]}"
                    task_id_map[key] = task_id

        schedule_with_tasks_ids = pd.DataFrame(data=None, index=schedule.index, columns=schedule.columns)

        for n_row, (interval, tasks) in enumerate(schedule.iterrows()):
            interval_start = interval.split(' - ')[0].split(' ')[-1]
            interval_end =   interval.split(' - ')[1].split(' ')[-1]
            
            for n_col, task_token in enumerate(tasks):
                key = f"{task_token}/{interval_start}/{interval_end}"
                # If task is scheduled within a correct time slot (as per workplan), then
                # choose appropriate task id
                if key in task_id_map:
                    schedule_with_tasks_ids.iloc[n_row][n_col] = task_id_map[key]
                # Else pick random task id for current task.
                # It is a valid scenario for infeasible solutions 
                # or if onqueue task doesn't cover entire shift 
                # and there is no other task assigned to that interval
                else:
                    schedule_with_tasks_ids.iloc[n_row][n_col] = random_token_to_task_id[task_token]

        return schedule_with_tasks_ids


    def add_constraints(self, problem, var_details, problem_type, elastic: "bool | list" = False):
        for rule_name, rule_details in self.rules_indexed.items():
            ConstraintConstructor(problem, rule_name, rule_details, var_details, problem_type).create_constraint(elastic=elastic)
        if problem_type == 'Problem2':
            # TODO: Add elastic here
            ConstraintConstructor(problem, 'workplan', {}, var_details, problem_type).add_constraints_from_workplan(elastic=elastic)

    def _create_dimensions_for_LpProb1(self) -> list:

        agents_num = range(len(self.agents))         # number of agents
        shifts_per_day_map = OrderedDict()
        days_in_week = []
        day_in_week_idx = 0

        for schedule_details in self.schedule_days.values():
            shift_duration = schedule_details['shift_duration']
            schedule_datetime_start = schedule_details['start']
            week_number = self._week_from_dashed_string(schedule_datetime_start)
            schedule_day_start = schedule_datetime_start.split(' ')[0]
            if week_number not in shifts_per_day_map.keys():
                shifts_per_day_map[week_number] = OrderedDict()
                days_in_week = []
            if schedule_day_start not in days_in_week:
                shift_idx = 0
                days_in_week.append(schedule_day_start)
                day_in_week_idx += 1
                shifts_per_day_map[week_number][day_in_week_idx-1] = OrderedDict()
            shifts_per_day_map[week_number][day_in_week_idx-1][shift_idx] = shift_duration
            shift_idx += 1
        
        self.shifts_per_day_map = shifts_per_day_map
        
        return shifts_per_day_map, agents_num

    def _set_agents_by_shift(self):
        shift_agent_map = {}
        worplan_agent_map = self._get_worplan_agent_map()
        for shift_num, shift_data in enumerate(self.schedule_days.values()):
            shift_agent_map.setdefault(shift_num, {'available_agents': [], 'partially_available_agents': []})
            workplans_agents_available = [agent for worplan_id in shift_data['workplan_id'] \
                                for agent in worplan_agent_map[worplan_id]\
                                    if agent not in shift_data['agents_to_exclude']]
            workplans_agents_partially_available = [agent for worplan_id in shift_data['workplan_id'] \
                                for agent in worplan_agent_map[worplan_id]\
                                    if agent in shift_data['partially_available_agents']]
            for agent in workplans_agents_available:
                if agent not in shift_agent_map[shift_num]['available_agents']:
                    shift_agent_map[shift_num]['available_agents'].append(agent)
            for agent in workplans_agents_partially_available:
                if agent not in shift_agent_map[shift_num]['partially_available_agents']:
                    shift_agent_map[shift_num]['partially_available_agents'].append(agent)
        self.shift_agent_map = shift_agent_map

    def _set_agent_availability(self):
        if not self.shifts_per_day_map:
            self._create_dimensions_for_LpProb1()
        shifts_per_day_map = self.shifts_per_day_map
        shift_idx = 0
        agent_availability_map = OrderedDict()
        shifts_data = list(self.schedule_days.values())
        for w, week_details in shifts_per_day_map.items():
                agent_availability_map.setdefault(w, {})
                for d, day_details in week_details.items():
                    agent_availability_map[w].setdefault(d, {})
                    for s in day_details.keys():
                        agent_availability_map[w][d].setdefault(s, {'agents_to_exclude': [], 
                                                                    'partially_available_agents': []})
                        agent_availability_map[w][d][s]['agents_to_exclude'] = shifts_data[shift_idx]['agents_to_exclude']
                        agent_availability_map[w][d][s]['partially_available_agents'] = shifts_data[shift_idx]['partially_available_agents']

                        shift_idx += 1
        self.agent_availability_map = agent_availability_map

    # TODO:
    # Add elastic constraint argument here!
    def _LpProb1( self, elastic: "bool | list" = False ) -> list:
        '''
        Use pulp to solve the agent working/not-working schedule constraint problem using 
        linear programming(LP) algorithm. 

        1. Start the instance of a LpProblem: pulp.LpProblem(name_str, sense = 'LpMaxmize' or 'LpMinimize')
        2. Create LpVariables. Binary category in this case
        3. Add constraints in either equality or inequality conditions.
        4. Building objective using LpObjective. 
        5. Use Solver to solve the problem, display the status and optimized values.
        '''

        # Allocating decision variables.
        shifts_per_day_map, agent_num = self._create_dimensions_for_LpProb1()
        agents = self.get_agents()
        
        var = {}
        min_var = {}
        for n in agent_num:
            for w, week_details in shifts_per_day_map.items():
                for d, day_details in week_details.items():
                    min_var[(n, w, d)] = pulp.LpVariable(f"day_{n}_{w}_{d}", cat = "Binary")
                    for s in day_details.keys():
                        var[(n, w, d, s)]  = pulp.LpVariable(f"schedule_{n}_{w}_{d}_{s}", cat = "Binary")
        log_message( "debug", f"here72c: var = {var}" )

        # The prob variable is created to contain the problem data   
        prob = LpProblem("Agents_scheduling", LpMinimize)

        self._set_agents_by_shift()
        self._set_agent_availability()


        # adding constraints: -----------

        # 1: for each shift, the numbers of working agents should be >=
        # the required numbers of agents
        self.required_agents_per_shift = self._compute_agents_per_shift()
        boundary = pulp.constants.LpConstraintGE
        shift_idx = 0
        for w, week_details in shifts_per_day_map.items():
                for d, day_details in week_details.items():
                    for s in day_details.keys():
                        try:
                            agents_on_shift = self.shift_agent_map[shift_idx]['available_agents']
                            variables_to_add = [var[(n, w, d, s)] for n, agent in enumerate(agents.keys()) \
                                                      if agent in agents_on_shift]
                            prob += pulp.LpConstraint(sum(variables_to_add),
                                                        boundary,
                                                        f'agents_from_forecast_w{w}_d{d}_s{s}',
                                                        self.required_agents_per_shift[shift_idx])
                            shift_idx += 1
                        except:
                            raise AssertionError(f"""len(shifts) of {len(week_details)} should equal
                            len(required_agents) of {len(self.required_agents_per_shift[shift_idx])}""" )
        # 2: each shift has to have its own workgoup agents
        # here we exclude agents that do not belong to current workplan/shift
        boundary = pulp.constants.LpConstraintEQ
        condition_value = 0
        shift_idx = 0
        for w, week_details in shifts_per_day_map.items():
                for d, day_details in week_details.items():
                    for s in day_details.keys():
                        agents_on_shift = self.shift_agent_map[shift_idx]['available_agents']
                        variables_to_add = [var[(n, w, d, s)] for n, agent in enumerate(agents.keys()) \
                                                      if agent not in agents_on_shift]
                        
                        prob += pulp.LpConstraint(sum(variables_to_add),
                                                        boundary,
                                                        f'agents_to_exclude_from_shift_w{w}_d{d}_s{s}',
                                                        condition_value)
                        shift_idx += 1

        #FIXME: This code is buggy. I comment that for the next release. We should correct it to enable the constraints fron rules.json for multiple shifts
        # 3: create variable indicating if an agent works on a particular day
        # if :
        #     for w, week_details in shifts_per_day_map.items():
        #         for d, day_details in week_details.items():
        #             for n, agent in enumerate(agents.keys()):
        #                 variables_to_add = [var[(n, w, d, s)] for s, shift_details in day_details.items()]
        #                 prob += pulp.LpConstraint(min_var[(n, w, d)] - sum(variables_to_add),
        #                                                 pulp.constants.LpConstraintGE,
        #                                                 f'n{n}_works_on_w{w}_d{d}_1',
        #                                                 0)
        #                 prob += pulp.LpConstraint(min_var[(n, w, d)],
        #                                                 pulp.constants.LpConstraintLE,
        #                                                 f'n{n}_works_on_w{w}_d{d}_2',
        #                                                 1)
                        
        #                 prob += pulp.LpConstraint(min_var[(n, w, d)] - sum(variables_to_add) - 4 * y_var[(n, w, d)],
        #                                                 pulp.constants.LpConstraintGE,
        #                                                 f'n{n}_works_on_w{w}_d{d}_3',
        #                                                 4)
        #                 prob += pulp.LpConstraint(min_var[(n, w, d)] + 4 * y_var[(n, w, d)],
        #                                                 pulp.constants.LpConstraintGE,
        #                                                 f'n{n}_works_on_w{w}_d{d}_4',
        #                                                 1)

        var_details = {
                'agents': agents,
                'agents_availability_map': self.agent_availability_map,
                'shifts_per_day_map': shifts_per_day_map,
                'variable': var,
                'min_variable': min_var
                }

        # TODO: Add elastic here too
        self.add_constraints(prob, var_details, 'Problem1', elastic=elastic)

        objective_vars = []
        for n in agent_num:
            for w, week_details in shifts_per_day_map.items():
                for d, day_details in week_details.items():
                    for s, _ in day_details.items():
                        objective_vars.append(var[(n,w,d,s)])

        prob.objective = sum(objective_vars)
        self._LpProb1_problem = prob
        return var, prob


    def _LpProb2( self, num_t_intervals, agents_per_shift, tasks_intervals, shift_name, elastic: "bool | list" = False) -> List:
        '''
        Previously LpProb2() in AshayScriptCleaning.py
        Working with the number of num_t_intervals and number of agents per shift, 
        set up variables, and constraints for problem solver, then return dataframes for
        small breaks, working num_t_intervals, long breakds, and training num_t_intervals.
        '''
        agents_num = len(agents_per_shift)
        def create_variable_for_lpprob2(task_symb):
            log_message( "debug", f"here25c1: setting up {task_symb} variables...")
            task_var = {
            (p, n): pulp.LpVariable(
                "{0}_{1}_{2}".format(task_symb, p, n), cat = "Binary")
                for p in range(num_t_intervals) for n in range(agents_num)
            }
            return task_var
        
        agents_forecasted_per_interval = self._compute_agents_per_shift_intervals(shift_name)

        log_message( "debug", f"here25a: _LpProb2() called with num_t_intervals={num_t_intervals}"
             + f" agents_per_shift={agents_num}" )

        # Generate PuLP variables -------------

        tasks_from_workplan = [self._map_category2token(x) for x in tasks_intervals.keys()]
        variables = {}
        for task_symb in tasks_from_workplan:
            variables[task_symb] = create_variable_for_lpprob2(task_symb)
        
        problem = LpProblem(shift_name, LpMinimize)    # instantitae an LpProblem
        
        # The problem variable is created to contain the problem data   
        obj = None
        onqueue_symb = self._get_symbol_onqueue()
        onqueue_var = variables[onqueue_symb]
        for interval in range(num_t_intervals):
            vars_to_sum = sum([onqueue_var[(interval, n_agent)] for n_agent in range(agents_num)])
            obj += agents_forecasted_per_interval[interval] - vars_to_sum
        problem += obj      

        # add constraints: ----------------------------------
        # constraint 1 : At any given period, break + onqueue + meal + training = 1
        log_message( "debug", f"here25f: num_t_intervals={num_t_intervals}")
        for p in range(num_t_intervals):
            for n in range(agents_num):
                log_message( "debug", f"here25g: p={p}, n={n}" )
                constraint_variables = []
                for task_variable in variables.values():
                    constraint_variables.append(task_variable[(p,n)])
                problem += pulp.LpConstraint(sum(constraint_variables),
                                            pulp.LpConstraintEQ,
                                            'one_task_per_interval' + '_i' + str(p) + '_a' + str(n),
                                            1)
        
        # constraint 2: meal break and short break cannot be together
        meal_symb = self._get_symbol_meal()
        break_symb = self._get_symbol_break()
        if meal_symb in tasks_from_workplan and break_symb in tasks_from_workplan \
            and 'meal' in tasks_intervals.keys() and 'break' in tasks_intervals.keys():
            for n in range(agents_num):
                for p in range(0, num_t_intervals-2):
                    constraint_vars1 = variables[meal_symb][(p,n)] + variables[break_symb][(p+1,n)]
                    constraint_vars2 = variables[break_symb][(p,n)] + variables[meal_symb][(p+1,n)]
                    problem += pulp.LpConstraint(constraint_vars1,
                                        pulp.LpConstraintLE,
                                        f'time_between_meal&break_a{n}' + f'_(m{p}-b{p+1})',
                                        1)
                    problem += pulp.LpConstraint(constraint_vars2,
                                        pulp.LpConstraintLE,
                                        f'time_between_break&meal_a{n}' + f'_(b{p}-m{p+1})',
                                        1)

        # constraint 3: meeting must be in the same intervals for each of the agent
        # NOTE: Here going over the intervals first, then over the agents
        meet_symb = self._get_symbol_meeting()
        if meet_symb in tasks_from_workplan and 'meeting' in tasks_intervals.keys():
            meet_var = variables[meet_symb]
            for interval in tasks_intervals['meeting']:
                constraint_vars = []
                meeting_length = interval['task_duration']
                for p in range(interval['start_task_interval'], interval['end_task_interval']+1):
                    sub_constraint_vars = [meet_var[(p,n)] for n in range(agents_num)]
                    constraint_vars.extend(sub_constraint_vars)
                condition_value = len(sub_constraint_vars) * meeting_length
                constraint_prefix = 'all_agents_on_meeting' + \
                    f'_i({interval["start_task_interval"]}_{interval["end_task_interval"]}_{interval["task_duration"]}_{interval["workplan_id"]})'
                problem += pulp.LpConstraint(sum(constraint_vars),
                                            pulp.LpConstraintEQ,
                                            constraint_prefix,
                                            condition_value)
        
        # constrain 4: for each shift, if possible the numbers of working agents should be >=
        # the required numbers of agents. Here we create elastic constraints for each interval
        # so pulp solver can adjust the number of agents per interval if there are other constraints
        # that contradict with this elastic one (for example workplan constraints)
        onqueue_symb = self._get_symbol_onqueue()
        penalty = 100
        if onqueue_symb in tasks_from_workplan and 'onqueue' in tasks_intervals.keys():
            onqueue_var = variables[onqueue_symb]
            for interval in range(num_t_intervals):
                constraint_vars = [onqueue_var[(interval, n_agent)] for n_agent in range(agents_num)]
                constraint1 = pulp.LpConstraint(
                    sum(constraint_vars),
                    pulp.LpConstraintGE,
                    f"agents_from_forecast_on_interval_{interval}",
                    agents_forecasted_per_interval[interval]
                )

                elastic_subproblem = pulp.FixedElasticSubProblem(
                    constraint1, penalty=penalty)
                problem.extend(elastic_subproblem)
        
        # constraints from rules
        var_details = {
                'agents_per_shift': agents_per_shift,
                'num_t_intervals': num_t_intervals,
                'tasks_intervals': tasks_intervals,
                'agents_per_interval': [self.schedule_days[shift_name]['intervals'][i][2] \
                                         for i in range(len(self.schedule_days[shift_name]['intervals']))],
                'variables': variables,
                'algo_configs': {'interval_length': self.get_interval_length(),
                                 'shift_duration': self.schedule_days[shift_name]['shift_duration']}
                }
        self.add_constraints(problem, var_details, 'Problem2', elastic=elastic)

        return variables, problem



    # TODO: Add elastic here
    def _compute_scheduled_agent_tasks_for_shift(self, agents: list, shift_name: str, elastic: "bool | list" = False) ->None:        
        '''
        Previously schedule_daily_shift() in AshaScriptCleaning.py
        Called for each shift_name one at a time.
        agents: agents working in the specified shift' label each agent. Simply use integers to 
        represent.
        shifts: label each shift. For example: Monday day shift is 0, afternoon is shift 1 
        Monday night shift is 2, etc.
        '''
        if agents:
            log_message( "debug", f"here15: inside _compute_scheduled_agent_tasks_for_shift() shift_name={shift_name}" )
            log_message( "debug", f"here15a: agents={agents}" )

            ## Create shift times based on index:
            log_message( "debug", f"here34a: shifts_per_day = {self.shifts_per_day}\n")
            shift_time_intervals = self.get_shift_intervals(shift_name)
            log_message( "debug", f"here15a2: shift_time_intervals={shift_time_intervals}")
            tasks_intervals = self.get_shift_tasks(shift_name)

            # FIXME:  the list of agents should be those that are working on this shift, not total agents
            log_message( "debug", f"here15b: agents (size {len(agents)}) =\n{agents}\n" )
            log_message( "debug", f"here15c: {shift_name} shift_time_intervals (size={len(shift_time_intervals)}) =\n {shift_time_intervals}..." )

            num_t_intervals = len( shift_time_intervals )  # num of time intervals

            # get list of agents working on this shift
            # agents = self.shift_agents_map[ shift_name ]
            # agents_per_shift = len(agents)     # TODO: get from Forecast   # FIXME KLUDGE
            # log_message( "debug", f"here15d: agents_per_shift = {agents_per_shift}" )
            
            ## Run the solver:

            # set up the variables and problem solver 
            pulp.apis.LpSolverDefault.msg = False    # suppress verbose output from CBC
            log_message( "debug", f"===========" )
            # log_message( "debug", f"here15e: calling _LpProb2 with periods={num_t_intervals}, agents_per_shift={agents_per_shift}\n" )
            # TODO: Add elastic here
            variables, problem = self._LpProb2(num_t_intervals, agents, tasks_intervals, shift_name, elastic=elastic)
            
            # log_message( "debug", f"here18a: _LpProb2() was called with {num_t_intervals} intervals, {agents_per_shift} agents per shift" )

            problem.solve()    # <<<<<<<<<<< run the solver on a single shift

            # TODO: add elastic here
            self._LpProb2_problem[shift_name] = problem
            self._LpProb2_problem_variables[shift_name] = variables

            self.set_agent_tasks_optimal_feasible_status(shift_name, LpStatus[problem.status])
            log_message( "debug", f"here19: time-intervals X agent activities solved for shift {shift_name}" )

            for i in variables.values():
                self._inspect_lpvar(i)

            schedule = self._agent_tasks_scheduling(variables, shift_time_intervals, agents)
            self.scheduled_agent_tasks_with_tokens[shift_name] = schedule
            schedule_with_task_ids = self._agent_tasks_scheduling_with_tasks_ids(shift_name, schedule)
            log_message( "debug", f"\nhere47: type(schedule)={type(schedule)}, schedule=\n{schedule}\n")
            self.scheduled_agent_tasks[shift_name] = schedule_with_task_ids

        else:
            message = f"There are no agents for the shift {shift_name}. Possible reasons: " \
                      "1. conflicting workgroup rules; 2. number of agents from forecast equals to 0 and min staff required rule is 0."
            error_key = "shift_no_agent_error"
            self.set_shift_error_messages(shift_name, error_key, message)
            self.set_agent_tasks_optimal_feasible_status(shift_name, 'N/A')
            self.scheduled_agent_tasks[shift_name] = []
         
        # TODO:  this function needs to be refactored to provide a return value

    def _create_shift_agents_map(self, schedule):
        agents = self.get_agents()
        shift_agents_map = OrderedDict()
        schedule_dict = schedule.to_dict()
        schedule_json = {}
        for shift, agents_dict in schedule_dict.items():
            schedule_json[ shift ] = {}
            shift_agents_map[shift] = []
            for agent_token, value in agents_dict.items():
                if value == self._get_symbol_working():     # "W"
                    shift_agents_map[shift].append({
                        'token': agents[agent_token]['token'],
                        'worgroup_id': agents[agent_token]['worgroup_id'],
                        'workplan_id': agents[agent_token]['workplan_id'],
                    })
            log_message( "debug", f"here24a: shift={shift}\nagents_dict={agents_dict}")
        return shift_agents_map

    # ======= end private _fn() methods ===================================



    # ============ start of implemented public  methods =====================

    # Interface public methods to be implemented by this concrete algorithm:


    def get_forecast( self ) ->str:    # move to the SchedulerInterface.py
        """the forecast that was set in the algo"""
        return self.forecast

    def get_violated_constraints(self) ->str:
        """
        return JSON with the set of constraints that were not satisfied
        """
        raise Exception( "get_violated_constraints() not implemented yet" )

    def monitor_progress(self, callback: Callable) -> str:
        """provide periodic progress statements to a client's callback function"""
        raise Exception( " monitor_progress() not implemented" )


    def compute_scheduled_agent_shifts(self) -> None:
        """
        using the previously provided inputs, generate the agent X shift -> {Working, Offwork}
        allocations.
        """
        if not self.schedule_days:
             self._create_schedule_days()
        log_message( "debug", f"here74a: # schedule days = {self.num_schedule_days}" )
        pulp.apis.LpSolverDefault.msg = False    # suppress verbose output from CBC

        lpvar, prob1 = self._LpProb1(elastic=False)
        prob1.solve()
        self.set_agent_shifts_optimal_feasible_status( LpStatus[prob1.status] )

        schedule = self._agent_shift_scheduling(lpvar)
        self.scheduled_agent_shifts_table = schedule

        shift_agents_map = self._create_shift_agents_map(schedule)
        self.shift_agents_map = shift_agents_map
        self.scheduled_agent_shifts = json.loads(schedule.to_json())
        log_message( "debug", f"here24b1: type(self.scheduled_agent_shifts)={type(self.scheduled_agent_shifts)}")
        log_message( "debug", f"here24b2: shift_agents_map (size={len(self.scheduled_agent_shifts)}) ="
            + f"{self.scheduled_agent_shifts}" )
        log_message( "info", "agent shift schedule computed" )
    

    def _comp_infeasible_constraints_prob1(self, include_rules: list = None, exclude_rules: list = None) -> set:
        """Calculate infeasible constraints for problem 1

        Args:
            include_rules (list, optional): Include only these rules. Defaults to None.
            exclude_rules (list, optional): Use all rules except these. Defaults to None.

        Returns:
            set: A set of infeasible rules
        """

        infeasible_rules = set()

        # Define defaults and get all rule ids
        elastic = True
        all_rules = [rule['ruleId'] for rule in self.rules]

        # Handle include_ and exclude_rules logic
        if isinstance(include_rules, list) and include_rules:
            elastic = [rule for rule in include_rules if rule in all_rules]
        elif isinstance(exclude_rules, list) and exclude_rules:
            elastic = [rule for rule in all_rules if rule not in exclude_rules]

        # Solve problem with elastic constraints
        lpvar, prob1 = self._LpProb1(elastic=elastic)
        prob1.solve()

        # Get all variables which have a penalry variable >= const.EPS
        penalized_vars = [var for var in prob1.variables() if var.value() >= const.EPS and 'penalty' in var.name]

        for rule_name, rule_params in self.rules_indexed.items():

            rule_id_params = {k: v for k, v in rule_params.items() if isinstance(v, dict) and 'rid' in v.keys()}

            for var in penalized_vars:
                if rule_name in var.name:
                    infeasible_rules.update({v["rid"] for k, v in rule_id_params.items() if k in var.name})

        return infeasible_rules


    def compute_infeasible_constraints_prob1(self, force: bool = False) -> set:
        """_summary_

        Args:
            force (bool, optional): _description_. Defaults to False.

        Returns:
            set: _description_
        """
        if not self.schedule_days:
             self._create_schedule_days()
        log_message( "debug", f"here74a: # schedule days = {self.num_schedule_days}" )
        pulp.apis.LpSolverDefault.msg = False    # suppress verbose output from CBC
        
        # Step 1: Solve the problem and check if infeasable
        lpvar, prob1 = self._LpProb1(elastic=False)
        prob1.solve()

        infeasible = prob1.status == -1

        # Step 2: Solve elastic problem and get penalized rules
        if infeasible or force:

            infeasible_rules = self._comp_infeasible_constraints_prob1(exclude_rules=["3", "5"])
            
            return infeasible_rules
        else:
            return {}


    def _comp_infeasible_constraints_prob2(self, agents: list, shift_name: str, include_rules: list = None, exclude_rules: list = None) -> Tuple[list, list]:
        """Calculate infeasible constraints for problem 2

        Args:
            include_rules (list, optional): Include only these rules. Defaults to None.
            exclude_rules (list, optional): Use all rules except these. Defaults to None.

        Returns:
            set: A set of infeasible rules
        """

        infeasible_rules = set()
        infeasible_workplan_rules = list()

        # Define defaults and get all rule ids
        elastic = True
        all_rules = [rule['ruleId'] for rule in self.rules]

        # Handle include_ and exclude_rules logic
        if isinstance(include_rules, list) and include_rules:
            elastic = [rule for rule in include_rules if rule in all_rules]
        elif isinstance(exclude_rules, list) and exclude_rules:
            elastic = [rule for rule in all_rules if rule not in exclude_rules]

        # Solve problem with elastic constraints
        shift_time_intervals = self.get_shift_intervals(shift_name)
        tasks_intervals = self.get_shift_tasks(shift_name)

        num_t_intervals = len( shift_time_intervals )  # num of time intervals
        agents_per_shift = len(agents)     # TODO: get from Forecast   # FIXME KLUDGE

        varialbes, prob2 = self._LpProb2(num_t_intervals, agents, tasks_intervals, shift_name, elastic=elastic)
        prob2.solve()

        # Get all variables which have a penalry variable >= const.EPS
        penalized_vars = [var for var in prob2.variables() if var.value() >= const.EPS and 'penalty' in var.name]

        # Find infeasible rules
        for rule_name, rule_params in self.rules_indexed.items():

            rule_id_params = {k: v for k, v in rule_params.items() if isinstance(v, dict) and 'rid' in v.keys()}

            for var in penalized_vars:
                if rule_name in var.name:
                    infeasible_rules.update({v["rid"] for k, v in rule_id_params.items() if k in var.name})

        infeasible_rules = list(infeasible_rules)
        
        def _rm_after(x: str, y: str) -> Tuple[str, str]:
            i = x.find(y)
            return (x[:i], x[i:]) if i >= 0 else (x, '')
        
        def _get_between(x: str, y1: str, y2: str) -> str:
            i1 = x.find(y1)
            i2 = x.find(y2)
            return x[i1+1:i2]

        # Find infeasible workplan constraints
        for var in penalized_vars:
            if "time_slot" in var.name:
                var_name, _ = _rm_after(var.name, "_elastic")
                var_name, time_slot_str = _rm_after(var_name, "_time_slot")
                # TODO: Agent is currently not used. Should it be used?
                rule, task, boundary, agent = var_name.split("_")
                time_slot_start, time_slot_end = _get_between(time_slot_str, '(', ')').split('_')

                d = {
                    "rule": rule,
                    "task": task,
                    "boundary": boundary,
                    # TODO: Convert to timestamps
                    "start": time_slot_start,
                    "end": time_slot_end,
                }

                infeasible_workplan_rules.append(d)

        # Remove duplicate elements
        infeasible_workplan_rules = [dict(t) for t in {tuple(d.items()) for d in infeasible_workplan_rules}]
        
        return infeasible_rules, infeasible_workplan_rules


    def compute_infeasible_constraints_prob2(self, force: bool = False) -> dict:
        """_summary_

        Args:
            force (bool, optional): _description_. Defaults to False.

        Returns:
            set: _description_
        """

        infeasible_rules = dict()
        
        # Step 1: loop through all the shifts
        for dow_shift in self.shift_agents_map:

            # Get shift name and agents on the shift
            shift_name = dow_shift
            agents_per_shift = self.shift_agents_map[shift_name]

            # Step 2: Solve a problem for a shift and check if it is infeasible
            shift_time_intervals = self.get_shift_intervals(shift_name)
            tasks_intervals = self.get_shift_tasks(shift_name)

            num_t_intervals = len( shift_time_intervals )  # num of time intervals
            # agents_per_shift = len(agents)     # TODO: get from Forecast   # FIXME KLUDGE

            _, prob2 = self._LpProb2(num_t_intervals, agents_per_shift, tasks_intervals, shift_name, elastic=False)
            prob2.solve()

            infeasible = prob2.status == -1

            # Step 3: Solve elastic problem and get penalized rules if needed
            if infeasible or force:
                _infeasible_rules_list, _infeasible_workplan_list = self._comp_infeasible_constraints_prob2(agents_per_shift, shift_name)
                if _infeasible_rules_list or _infeasible_workplan_list:
                    infeasible_rules[shift_name] = {}
                if _infeasible_rules_list:
                    infeasible_rules[shift_name]["rules"] = _infeasible_rules_list
                if _infeasible_workplan_list:
                    infeasible_rules[shift_name]["workplan"] = _infeasible_workplan_list
            else:
                pass

        return infeasible_rules


    def compute_scheduled_agent_tasks( self ) -> None:
        """ Public method to schedule the onqueue, training, break, meal, meeting activities
        of agents across all the shift time intervals.  
        Execute the algorithm and generate a schedule in JSON format using previously set 
        rules and forecast JSONs.
        if these have not previously been set in the algorithm instance.
        """
        log_message( "debug", "here14: starting compute_scheduled_agent_activites()...")
        log_message( "debug", "allocating activities for the shifts..." )
        
        if not self.schedule_days:    # make sure we've created the schedule_days dict
             self._create_schedule_days()

        # ensure that the agent X shifts working/not-working schedule has been computed
        if not self.scheduled_agent_shifts:
            log_message( "debug", "here36a: agent x shifts not previously computed.  Running now..." )
            self.compute_scheduled_agent_shifts()

        log_message( "debug", f"here14b: self.shift_agents_map has {len(self.shift_agents_map.keys())} elements" )
        log_message( "debug", f"here14c: shift_agents_map = {self.shift_agents_map}\n")

        # solve the schedule for each shift individually
        shift_index = 0
        scheduled_activities = {}
        for dow_shift in self.shift_agents_map:

            log_message( "debug", f"here37a: dow_shift={dow_shift}")
            shift_name = dow_shift
            agents_on_the_shift = self.shift_agents_map[shift_name]
            log_message( "debug", f"here37b: agents_on_the_shift={agents_on_the_shift}")
            log_message( "debug", f"here23a: shift_index={shift_index}, name={shift_name}")
            # KS:  15-min increments  tasks assigned
            # FIXME: this loop needs to limit the shift_index between 0 and 2
            self._compute_scheduled_agent_tasks_for_shift( agents_on_the_shift, shift_name)
            shift_index += 1   # FIXME: we are improperly incrementing the shift with each dow 

        if DEBUGMODE == True:
            # TODO: write schedule to the SCHEDULED_AGENT_TASKS_FILE
            scheduled_activities_json = self.get_agent_tasks_schedule()
            with open( SCHEDULED_AGENT_TASKS_FILE, 'w' ) as fats:
                json.dump( scheduled_activities_json, fats, indent=3 )
            
            self.scheduled_agent_shifts_table.to_csv(SCHEDULED_AGENT_SHIFTS_FILE_CSV)
            
            df_day_list = []

            for shift in scheduled_activities_json:
                df_shift_list = []
                for agent in shift["agent-tasks"]:
                    df = pd.DataFrame(agent["tasks"])
                    df["task"] = df["taskId"].apply(lambda x: list(self.tasktoken2workplantask.keys())\
                        [list(self.tasktoken2workplantask.values()).index(int(x))])
                    df['agent'] = self.agents_to_agenttokens_map[ agent["agentId"] ]
                    df_shift_list.append(df.drop('taskId', axis=1))
                df = pd.concat(df_shift_list, ignore_index=True)
                df['shift'] = shift["shift"]
                df_day_list.append(df)
            self.scheduled_agent_tasks_table = pd.concat(df_day_list, ignore_index=True)
            pd.concat(df_day_list, ignore_index=True).to_csv(SCHEDULED_AGENT_TASKS_FILE_CSV, index=False)

            log_message( "debug", f"scheduled_agent_tasks written to file {SCHEDULED_AGENT_TASKS_FILE}"
            + " and to {SCHEDULED_AGENT_TASKS_FILE_CSV}")

        log_message( "debug", "\ndone with running solver #2 for time-interval X agent => {activity} allocation!" )
        log_message( "debug", f"here22: solution status for all shifts: {self.get_agent_tasks_optimal_feasible_status()}\n")
        log_message( "info", "agent tasks schedule computed" )

