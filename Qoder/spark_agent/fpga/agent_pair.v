// Hardware-internal experiment. No host-provided neural action, observation or prediction.
// Snapshots are taken only between complete trials, never during a synaptic write.
module agent_lane(
    input wire clk, input wire rst, input wire [4:0] phase,
    input wire save, input wire restore, input wire alt, input wire flip,
    input wire freeze, input wire cut_return,
    output wire [15:0] tick, output wire [79:0] record
);
    wire [1:0] action;
    wire [2:0] sense,observed;
    wire answer,outcome;
    wire [7:0] budget,prediction;
    wire [23:0] motor_times;
    wire [15:0] read_times,weight_sum;
    agent_world world(.clk(clk),.rst(rst),.step(phase==17),.save(save),.restore(restore),
        .alt(alt),.action(action),.sense(sense),.feedback(answer),.tick(tick),.budget(budget));
    neural_core core(.clk(clk),.rst(rst),.phase(phase),.save(save),.restore(restore),
        .freeze(freeze),.cut_return(cut_return),.sense(sense),.feedback(answer^flip),
        .action(action),.prediction(prediction),.motor_times(motor_times),.read_times(read_times),
        .weight_sum(weight_sum),.observed(observed),.outcome(outcome));
    assign record={weight_sum,read_times,motor_times,budget,prediction,2'b0,outcome,observed,action};
endmodule

module agent_pair(
    input wire clk,input wire rst,input wire busy,
    output wire valid,output wire [191:0] payload,output reg fault
);
    localparam [4:0] SNAP=18, BACK=19, WAIT_TX=20, PAUSE=21;
    reg [4:0] state;
    reg [1:0] run_id;
    wire [15:0] tick_a,tick_b;
    wire [79:0] a,b;
    wire save=state==SNAP, restore=state==BACK;
    // Pass 0: natural branches, pass 1: exact replay, pass 2: one changed feedback.
    // After logging pass 2 both grow on without a host, rather than resetting the learners.
    wire intervene=run_id==2 && tick_b==72;
    wire [4:0] phase=fault?PAUSE:state;
    agent_lane a_lane(.clk(clk),.rst(rst),.phase(phase),.save(save),.restore(restore),
        .alt(1'b0),.flip(1'b0),.freeze(1'b0),.cut_return(1'b0),.tick(tick_a),.record(a));
    agent_lane b_lane(.clk(clk),.rst(rst),.phase(phase),.save(save),.restore(restore),
        .alt(1'b1),.flip(intervene),.freeze(1'b0),.cut_return(1'b0),.tick(tick_b),.record(b));
    assign payload={b,a,tick_a,6'd0,run_id,8'hb4};
    assign valid=state==17 && !fault && !rst;
    always @(posedge clk) begin
        if(rst) begin state<=WAIT_TX; run_id<=0; fault<=0; end
        else if(fault) state<=PAUSE;
        else if(tick_a!=tick_b || (state==17 && (busy || (run_id==0 && tick_a<72 && a!=b)))) begin
            fault<=1; state<=PAUSE;
        end else case(state)
            WAIT_TX: if(!busy) state<=0;
            SNAP: state<=WAIT_TX;
            BACK: state<=WAIT_TX;
            17: begin
                if(run_id==0 && tick_a==71) state<=SNAP;
                else if(run_id<2 && tick_a==383) begin state<=BACK; run_id<=run_id+1'b1; end
                else begin
                    if(run_id==2 && tick_a==383) run_id<=3;
                    state<=WAIT_TX;
                end
            end
            default: state<=state+1'b1;
        endcase
    end
endmodule
