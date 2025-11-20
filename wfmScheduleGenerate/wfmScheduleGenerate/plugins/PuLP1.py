#!/usr/bin/env python3
# Ashay's top-level / overall schedule generation code
# this was his original agent_wise_shift_wise_schedule.py but with K.S. changes
# aimed at getting it to run, and refactoring it.
#
# TODO:
# * reduce the verbose output of PuLP CBC 
# * refactor the algorithm-agnostic imports, moving to the SchedulerAlgorithmInterface.py
# * get PuLP1 working as a plugin, then clean up (refactor, variable name improvements)
# Developed circa 2023-01-10
       
import pandas as pd
# import numpy as np
# import scipy as sp
# import seaborn as sns
#import matplotlib.pyplot as plt
#from pandas.plotting import table
import os, sys, json
from pulp import *
import pulp.apis
from typing import *
# from tabulate import tabulate
#from time import sleep
from datetime import datetime
import sys, os
sys.path.append(os.path.join(os.path.dirname(__file__), '.', 'lib'))
import lib

from SchedulerAlgorithmInterface import ISchedulerAlgorithm, log_message, DEBUGMODE

SCHEDULED_AGENT_SHIFTS_FILE_CSV = 'scheduled_agent_shifts.csv'
SCHEDULED_AGENT_SHIFTS_FILE_JSON = 'scheduled_agent_shifts.json'
SCHEDULED_AGENT_TASKS_FILE = 'scheduled_agent_tasks.json'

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


class PuLP1( ISchedulerAlgorithm ):   # implements the SchedulerAlgorithmInterface

    name = 'PuLP1'
    description = 'First implementation using the simple PuLP1 linear programming algorithm'

    def __init__( self ):

        super().__init__()
        self.status2string_map = {
            1,  "Optimal",
            0,  "Not Solved",
            -1, "Infeasible",
            -2, "Unbounded",
            -3, "Undefined"
        }

        # log some traceability details to aid in log analytics to understand user behavior
        log_message( "info", "product: WFM" )
        log_message( "info", "UC36: Generate a schedule for a single workgroup's agents" )
        log_message( "info", "R003: Scheduler algorithm & service: PuLP1 algorithm" )
        log_message( "info", f"PuLP module version is {pulp.__version__}" )


    # ========== algorithm-specific functions =====================


    def _compute_agents_per_shift( self ) -> int:
        """given the provided forecast data, determine number of agents needed"""
        # TODO:  logic, but use '4' for now
        num_agents_needed = len(self.get_agents())
        agents_per_shift = [num_agents_needed for s in self.shift_names]   # FIXME: TODO: get from Forecast
        return agents_per_shift

    def _agent_shift_scheduling(self, var: dict ) -> dict:
        '''
          schedule agents as to whether working (W) or home (H)
        '''
        schedule = pd.DataFrame(data=None, index = self.agents, columns = self.shift_names)
        for k, v in var.items():
            n, s = k[0], k[1]
            if(int(value(v)) == 1):     # v is a dataframe, NOT a LpVariable!
                schedule.iloc[n][s] = "W" # pulp.value()
            else:
                schedule.iloc[n][s] = "H"

        return schedule

    def _inspect_lpvar( self, lpvar: pulp.LpVariable ) -> None:
        log_message( "debug", f"type(lpvar)={type(lpvar)}" )
        log_message( "debug", f"\n\nhere19f: inspecting ..." )
        for k, v in lpvar.items():
            p, n = k[0], k[1]
            log_message( "debug", f"({p},{n}): {v.varValue} " )

    def _agent_tasks_scheduling(self, on_queue, meal_break, short_break, training, period_names, 
        agent_id_working_in_shift) -> pd.DataFrame:
        '''
           for a given shift, collect the solved tasks per agent on the shift.
           Translate the algorithm's vectors into matrix with symbols
          previously agent_scheduling2() in AshayScriptCleaning.py)
          All parameters are of type pulp.LpProblem
          schedule agents as to which activity type and when, at 15-min resolution
        '''
        log_message( "debug", f"here20: inside _agent_tasks_scheduling()" )

        # sanity checking params
        log_message( "debug", f"here20b1: period_names={period_names}")
        log_message( "debug", f"here20b3: period_names has len {len(period_names)}")
        log_message( "debug", f"here20b2: agent_id_working_in_shift={agent_id_working_in_shift}" )
        schedule = pd.DataFrame(data=None, index=period_names, columns =agent_id_working_in_shift)
        schedule_last_row = len(period_names)
        log_message( "debug", f"\nhere20i: type(schedule)=\n{type(schedule)}\nschedule_last_row={schedule_last_row}\nschedule= \n{schedule}\n" )

        queue_sym = self._get_symbol_onqueue()
        meal_sym = self._get_symbol_meal()
        break_sym = self._get_symbol_break()
        train_sym = self._get_symbol_training()
        log_message( "debug", f"20b8: symbols: queue_sym={queue_sym}, meal_sym={meal_sym}, break_sym={break_sym}, train_sym={train_sym}\n")
        #log_message( "debug", f"here20c: type(on_queue) = {type(on_queue)}  len={len(on_queue)}" )
        #log_message( "debug", f"here20d: on_queue.items() = {on_queue.items()}..."  )

        log_message( "debug", f"\nhere35a: shifts_per_day=\n{self.shifts_per_day}\n")

        log_message( "debug", f"here20b4: about to collect on_queue time activities:" )
        log_message( "debug", f"here20b5:  len on_queue.items() = {len(on_queue.keys())}")
        log_message( "debug", f"here20b6:  some sample items:  {on_queue.items()}" )
        #log_message( "debug", f"here20b8: testing schedule[current_index of 36]: {schedule[36][0]}")

        # collect the set of scheduled tasks
        current_index = 0
        # cycle thru time-intervals/periodcs and number of agents n:
        for k, v in on_queue.items():
            p, n = k[0], k[1]            
            current_index = p*2 # to make the periods 32, and not 16.. because, 8 hrs = 32 periods of 15 mins each
            if current_index >= schedule_last_row:
                break
            if v.varValue == 1:     # here v (of on_queue) is an instance of pulp.pulp.LpVariable !
                #log_message( "debug", f"here20g1: queue period p={p}, n={n}, v={v}, current_index={current_index}" )
                schedule.iloc[current_index][n] = queue_sym
                current_index+=1
                schedule.iloc[current_index][n] = queue_sym   # adjacent 2nd 15-min interval

        #current_index = 0
        log_message( "debug", f"here20b7: scoring for {meal_sym} len={len(meal_break.keys())}...")
        for k, v in meal_break.items():
            p, n = k[0], k[1]
            log_message( "debug", f"here20m1: p={p}, n={n}, v.varValue={v.varValue}")
            current_index = p*2 # to make the periods 32, and not 16.. because, 8 hrs = 32 periods of 15 mins each
            # TODO: handle different time sizes for meals; currently assuming 1 hr
            if p>15:
                break
            if current_index >= schedule_last_row:
                break
            log_message( "debug", f"here20m2: meal period p={p}, n={n}, v={v.varValue}, current_index={current_index}" )
            if v.varValue == 1:
                schedule.iloc[current_index][n] = meal_sym     
                current_index+=1
                schedule.iloc[current_index][n] = meal_sym
                
        #current_index = 0
        log_message( "debug", f"here20b8: scoring for {break_sym} ...")
        for k, v in short_break.items():
            p, n = k[0], k[1]
            if current_index >= schedule_last_row:
                break
            current_index = p*2
            log_message( "debug", f"here20n: short_break period p={p}, n={n}, v={v}, current_index={current_index}")
            if v.varValue == 1:
                log_message( "debug", f"here20b9: **** SHORT BREAK FOUND ****" )
                try:
                    # This is a KLUDGE to hide a bug.  FIXME later
                    schedule.iloc[current_index][n] = break_sym
                    current_index+=1
                    schedule.iloc[current_index][n] = break_sym
                except Exception as e:   # KLUDGE to hide bug
                    log_message( "info", "here20b10: for break task, got error {e}")



                # if current_index >= schedule_last_row:
                #     break
                # schedule.iloc[current_index][n] = break_sym
                # current_index+=1
                # if current_index >= schedule_last_row:
                #     break
                # schedule.iloc[current_index][n] = break_sym



        #current_index = 0
        log_message( "debug", f"here20b10: scoring for {train_sym} ...")
        for k, v in training.items():
            p, n = k[0], k[1]
            #log_message( "debug", f"here20o: training period p={p}, n={n}, v={v}, current_index={current_index}")
            if current_index >= schedule_last_row:
                break
            current_index = p*2
            if v.varValue == 1:
                log_message( "debug", f"here21c: ***** training scheduled at p={p}, n={n} ")
                schedule.iloc[current_index][n] = train_sym # pulp.value()
                current_index+=1
                schedule.iloc[current_index][n] = train_sym
        
        log_message( "debug", f"here20j: schedule=\n{schedule}" )
        return schedule


    def _LpProb1( self ) -> list:
        '''
        Use pulp to solve the agent working/not-working schedule constraint problem using 
        linear programming(LP) algorithm. 

        1. Start the instance of a LpProblem: pulp.LpProblem(name_str, sense = 'LpMaxmize' or 'LpMinimize')
        2. Create LpVariables. Binary category in this case
        3. Add constraints in either equality or inequality conditions.
        4. Building objective using LpObjective. 
        5. Use Solver to solve the problem, display the status and optimized values.
        '''

        # Allocating decision variables.    n = # agents, s = # shifts
        num_schedule_days = self._get_num_schedule_days()
        log_message( "debug", f"here72a: num_schedule_days = {num_schedule_days}")
        # if self.shift_names == None:
        #     num_weeks = self.get_num_weeks()
        #     self._create_shift_names( num_schedule_days )
        shifts = range( len( self.shift_names ) )  # number of shifts
        agents = range( len( self.agents ) )         # number of agents
        log_message( "debug", f"here72b: # shifts = {shifts}, # agents = {agents}" )
        var = {
         (n, s): pulp.LpVariable( "schedule_{0}_{1}".format(n, s), cat = "Binary") 
                for n in agents    for s in shifts
        }
        log_message( "debug", f"here72c: var = {var}" )

        # The prob variable is created to contain the problem data   
        prob = LpProblem("Agents_scheduling",LpMinimize)


        # adding constraints: -----------

        # 1: agents do not work in two consecutive shifts (i.e. out of 3 shifts in a day, work for max 1)
        ## If agent works for a night shift, he/she will take a next day off

        for n in agents:
            for s in shifts: 
                if s==shifts[-2]:
                    prob.addConstraint(var[(n,s)] + var[(n, s+1)] <= 1)
                elif s == shifts[-1]:
                    prob.addConstraint(var[(n,s)] <= 1)
                else:
                    prob.addConstraint(var[(n,s)] + var[(n, s+1)] + var[(n, s+2)] <= 1)
                    
        #                 TODO: One possible place to debug
        #             elif(s>0 and s%3 == 0 and s == shifts[-1]):
        #                 prob.addConstraint(var[(n,s)] + var[(n, s+1)] <= 1)
        #             elif s%2 == 1 and s < shifts[-1]:
        #                 # night shift. Do not forget to add condition that the last
        #                 # shift in the scheduling does not count.
                    
                    
        # add constraints:
        # Request PTO or take a specific day off:
        #     for n in agents:
        #         if str(n) in shift_off:
        #             for s in shift_off[str(n)]:
        #                 prob.addConstraint(
        #                 var[(n, s)] == 0
        #                 )


        # add constraint:
        # 2: Working shifts should be either 0 to 5 in a week, per agent
        ## Here the first calculation is based on 
        for n in agents:
            prob.addConstraint(
                sum( var[(n,s)] for s in shifts) <= self.max_shifts_per_agent_per_week 
            )
            prob.addConstraint(
                sum( var[(n,s)] for s in shifts) >= self.min_shifts_per_agent_per_week 
            )


        #     for n in agents:
        #         prob.addConstraint(
        #         sum(var[(n, s)] for s in shifts if s%2) <= 1
        #         )


        # add constraint:
        # 3: for each shift, the numbers of working agents should be >=
        # the required numbers of agents
        self.required_agents_per_shift = self._compute_agents_per_shift()   #FIXME (use Forecast)
        #assert self.required_agents_per_shift[0]
        log_message( "debug", f"here55: sample agents per shifts array: {self.required_agents_per_shift[0:5]}...\n")
        for s in shifts:
            try:
                prob.addConstraint( sum(var[(n,s)] for n in agents) >= self.required_agents_per_shift[s] )
            except:
                raise Exception(f"len(shifts) of {len(shifts)} should equal len(required_agents) of {len(required_agents)}" )

        # add objective: minimize the numbers of total agents required
        # agent_working = []
        # for s in shifts:
        #     agent_shift = sum(var[(n, s)] for n in agents)
        #     agent_working.append(
        #     pulp.LpVariable("agents_%d"%(s,), cat = 'Integer', lowBound = 0)
        #     )

        prob.objective = sum(var[(n,s)] for n in agents for s in shifts)

        return var, prob


    def _LpProb2( self, num_t_intervals, agents_per_shift) -> List:
        '''
        Previously LpProb2() in AshayScriptCleaning.py
        Working with the number of num_t_intervals and number of agents per shift, 
        set up variables, and constraints for problem solver, then return dataframes for
        small breaks, working num_t_intervals, long breakds, and training num_t_intervals.
        '''

        log_message( "debug", f"here25a: _LpProb2() called with num_t_intervals={num_t_intervals}"
            + f" agents_per_shift={agents_per_shift}" )


        #agents_per_shift = 4  # testing

        # Generate PuLP variables -------------

        # FIXME: need to dimension the LpVariables based on workplan data
        
        # Small breaks   num_t_intervals X agentsPerShift
        break_sym = self._get_symbol_break()
        log_message( "debug", f"here25c1: setting up {break_sym} variables...")
        brk = {
         (p, n): pulp.LpVariable(
            "{0}_{1}_{2}".format(break_sym, p, n), cat = "Binary")
            for p in range(num_t_intervals) for n in range(agents_per_shift)
        }

        # Working (on queue) num_t_intervals
        queue_sym = self._get_symbol_onqueue()
        log_message( "debug", f"here25d: setting up queue variables" )
        q = {
         (p, n): pulp.LpVariable(
            "{0}_{1}_{2}".format(queue_sym, p, n), cat = "Binary")
            for p in range(num_t_intervals) for n in range(agents_per_shift)
        }
        
        # Long Break (meal)
        meal_sym = self._get_symbol_meal()
        m = {
         (p, n): pulp.LpVariable(
            "m{0}_{1}_{2}".format( meal_sym, p, n), cat = "Binary")
            for p in range(num_t_intervals) for n in range(agents_per_shift)
        }
        
        # Training period
        train_sym = self._get_symbol_training()
        t = {
         (p, n): pulp.LpVariable(
            "t{0}_{1}_{2}".format(train_sym, p, n), cat = "Binary")
            for p in range(num_t_intervals) for n in range(agents_per_shift)
        }
        
        problem = LpProblem("Shift",LpMinimize)    # instantitae an LpProblem
        
        # The problem variable is created to contain the problem data   
        obj = None
        for p in range(num_t_intervals):
            for n in range(agents_per_shift):
                obj += q[(p,n)] + brk[(p,n)] + m[(p,n)] + t[(p,n)]
        problem += obj
                

        # add constraints: ----------------------------------

        # TODO: need to replace this hard-coding of constraints with rules data driven constraints
        # Note: problem.addConstraint() is deprecated on PuLP in favor of += instead

        interval_len = self._get_t_interval_length()

        # constraint 1 : At any given period, brk + q + m + t = 1
        log_message( "debug", f"here25f: num_t_intervals={num_t_intervals}")
        for p in range(num_t_intervals):
            for n in range(agents_per_shift):
                #problem.addConstraint(q[(p,n)] + b[(p,n)] + m[(p,n)] + t[(p,n)]== 1)
                log_message( "debug", f"here25g: p={p}, n={n}" )
                log_message( "debug", f"here25h: q={q[(p,n)]},  brk= {brk[(p,n)]}, m = {m[(p,n)]}, t = {t[(p,n)]}")
                problem +=  brk[(p,n)] + m[(p,n)] + q[(p,n)] + t[(p,n)] == 1

        # constraint 2 : minimum agents working per period = 2
        for p in range(0,num_t_intervals):
            d = None
            for n in range(agents_per_shift):
                d += q[(p,n)] 
            problem += d >= 2
            
            
        # constraint 3: onqueue should be 13 working num_t_intervals      
        for n in range(agents_per_shift):
            problem.addConstraint(
                #sum(q[(p,n)] for p in range(num_t_intervals)) == 11
                sum(q[(p,n)] for p in range(num_t_intervals)) >= 13   # KS code
            )
        
        # constraint: at least 2 30-min breaks during the shift
        for n in range(agents_per_shift):
            problem.addConstraint(
                sum(brk[(p,n)] for p in range(1, num_t_intervals)) == 4
            )
            
        # constraint: 4 x 15min = 60 min of meal time
        for n in range(agents_per_shift):
            problem.addConstraint(
                sum(m[(p,n)] for p in range(1, num_t_intervals)) == 4
            )
            
        # constraint: no more than 1 x 60min of training
        for n in range(agents_per_shift):   # training
            problem.addConstraint(
                sum(t[(p,n)] for p in range(1, num_t_intervals)) <= 4
            )
         
        # constraint 5: consecutive 4 meal num_t_intervals of 1 hour (4 x 15 min period = 1hr)
        for n in range(agents_per_shift):
            for p in range(0,num_t_intervals-4):
                g = None
                g += m[(p,n)] + m[(p+1,n)] + m[(p+2,n)] + m[(p+3,n)]
                problem += g == 1
                
                
       # constraint 6: consecutive 4 x 15min training = 1 hour (1 period = 15 mins)
        for n in range(agents_per_shift):
            for p in range(0,num_t_intervals-4):
                h = None
                h += t[(p,n)] + t[(p+1,n)] + t[(p+2,n)] + t[(p+3,n)]
                #log_message( "debug", f"here21b: h={h}")
                problem += h == 1
        
        
        #constraint 7: meal break and short break cannot be together
        for n in range(agents_per_shift):
            for p in range(0,num_t_intervals-2):
                a = None
                b = None
                a += m[(p,n)] + brk[(p+1,n)]
                b += brk[(p,n)] + m[(p+1,n)]
                problem += a == 0
                problem += b == 0

        return brk,q,m,t, problem



    def _compute_scheduled_agent_tasks_for_shift(self, agents: list, shift_name: str) ->None:
        '''
        Previously schedule_daily_shift() in AshaScriptCleaning.py
        Called for each shift_name one at a time.
        agents: agents working in the specified shift' label each agent. Simply use integers to 
        represent.
        shifts: label each shift. For example: Monday day shift is 0, afternoon is shift 1 
        Monday night shift is 2, etc.

        FIXME:  with this per-shift schedule generation we are not optimizing for per-week 
        constraints like number of hrs worked per week, etc.
        '''
        
        log_message( "debug", f"here15: inside _compute_scheduled_agent_tasks_for_shift() shift_name={shift_name}" )
        log_message( "debug", f"here15a: agents={agents}" )

        ## Create shift times based on index:
        log_message( "debug", f"here34a: shifts_per_day = {self.shifts_per_day}\n")
        shift_time_intervals = self.get_shift_intervals( shift_name )
        log_message( "debug", f"here15a2: shift_time_intervals={shift_time_intervals}")

        # FIXME:  the list of agents should be those that are working on this shift, not total agents
        log_message( "debug", f"here15b: agents (size {len(agents)}) =\n{agents}\n" )
        log_message( "debug", f"here15c: {shift_name} shift_time_intervals (size={len(shift_time_intervals)}) =\n {shift_time_intervals}..." )

        num_t_intervals = len( shift_time_intervals )  # num of time intervals

        # get list of agents working on this shift
        # agents = self.shift_agents_map[ shift_name ]
        agents_per_shift = len(agents)     # TODO: get from Forecast   # FIXME KLUDGE
        log_message( "debug", f"here15d: agents_per_shift = {agents_per_shift}" )

        ## Run the solver:

        # set up the variables and problem solver 
        pulp.apis.LpSolverDefault.msg = False    # suppress verbose output from CBC
        log_message( "debug", f"===========" )
        log_message( "debug", f"here15e: calling _LpProb2 with periods={num_t_intervals}, agents_per_shift={agents_per_shift}\n" )
        brk,q,m,t, problem = self._LpProb2( num_t_intervals, agents_per_shift )
        log_message( "debug", f"here18a: _LpProb2() was called with {num_t_intervals} intervals, {agents_per_shift} agents per shift" )

        problem.solve()    # <<<<<<<<<<< run the solver on a single shift

        #log_message( "debug", f"here18b:\nq={q.items()}, brk={brk.items()}" )
        self.set_agent_tasks_optimal_feasible_status( shift_name, problem.status )
        log_message( "debug", f"here19: time-intervals X agent activities solved for shift {shift_name}" )
        log_message( "debug", f"here19b: for shift {shift_name} q={q}\n\nhere19c: shift_time_intervals={shift_time_intervals}" )
        log_message( "debug", f"here19e: \n\nbrk={brk} \n\nq={q}\n\nl={m}\n\nt={t}" )

        for i in brk,q,m,t:
            self._inspect_lpvar( i )

        schedule = self._agent_tasks_scheduling( q, m, brk, t, shift_time_intervals, agents )
        #schedule['Shift'] = shift_name
        log_message( "debug", f"\nhere47: type(schedule)={type(schedule)}, schedule=\n{schedule}\n")
        self.scheduled_agent_tasks[shift_name] = schedule
         
        # TODO:  this function needs to be refactored to provide a return value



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

        lpvar, prob1 = self._LpProb1()
        prob1.solve()
        self.set_agent_shifts_optimal_feasible_status( LpStatus[prob1.status] )
        agent_ids = self.get_agents()
        shift_names = self.shift_names

        schedule = pd.DataFrame(data=None, index = agent_ids, columns = shift_names)
        for k, v in lpvar.items():
            n, s = k[0], k[1]
            if( v.varValue == 1 ):
                schedule.iloc[n][s] = self._get_symbol_working()     # standard "W"
            else:
                schedule.iloc[n][s] = self._get_symbol_off_work()    # standard "H"

        shift_agents_map = OrderedDict()
        schedule_dict = schedule.to_dict()
        schedule_json = {}
        for shift, agents_dict in schedule_dict.items():
            schedule_json[ shift ] = {}
            shift_agents_map[shift] = []
            for agent, value in agents_dict.items():
                if value == self._get_symbol_working():     # "W"
                    shift_agents_map[shift].append(agent)
            log_message( "debug", f"here24a: shift={shift}\nagents_dict={agents_dict}")

        self.shift_agents_map = shift_agents_map
        self.scheduled_agent_shifts = json.loads(schedule.to_json())
        log_message( "debug", f"here24b1: type(self.scheduled_agent_shifts)={type(self.scheduled_agent_shifts)}")
        log_message( "debug", f"here24b2: shift_agents_map (size={len(self.scheduled_agent_shifts)}) ="
            + f"{self.scheduled_agent_shifts}" )
        log_message( "info", "agent shift schedule computed." )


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
            log_message( "debug", f"scheduled_agent_tasks written to file {SCHEDULED_AGENT_TASKS_FILE}")

        log_message( "debug", "\ndone with running solver #2 for time-interval X agent => {activity} allocation!" )
        log_message( "debug", f"here22: solution status for all shifts: {self.get_agent_tasks_optimal_feasible_status()}\n")
        log_message( "info", "agent tasks schedule computed" )

