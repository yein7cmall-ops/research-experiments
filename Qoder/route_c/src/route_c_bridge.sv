`timescale 1ns/1ps
`default_nettype none
// Draft, no device pins. The caller owns both cores exclusively from request
// to done. F01 must already be live with no outstanding feedback. On error,
// quarantine this trial; the bridge does not reset or reprogram either core.
// This is an observation port, NOT an actuator or evidence of planning.
module route_c_bridge(
 input wire clk, rst, request,
 input wire [15:0] cue,
 input wire demand,
 input wire [4:0] reserve,
 input wire second_pair, mask_late,
 output wire idle, output reg done, fault, valid,
 output wire bg_start, output wire [7:0] bg_op, output wire [87:0] bg_packet,
 input wire bg_available, bg_done, input wire [127:0] bg_result,
 output wire nn_start, output wire [7:0] nn_op, output wire [255:0] nn_packet,
 input wire nn_done, input wire [47:0] nn_result,
 input wire [31:0] nn_left, nn_right,
 output reg [95:0] observed, output reg [63:0] presented,
 output reg signed [31:0] left_score, right_score,
 output reg [4:0] motor_record
);
 localparam [3:0] IDLE=0, MATCH=1, WAIT_MATCH=2, READ_WAVES=3, WAIT_WAVES=4,
                  SENSE=5, WAIT_SENSE=6, CANCEL=7, WAIT_CANCEL=8, FAILED=9;
 reg [3:0] state;
 reg [15:0] held_cue, ticks;
 reg held_demand, late_pair, ablate;
 reg [4:0] fuel;
 reg no_frontier;
 wire [31:0] early=late_pair ? bg_result[63:32] : bg_result[31:0];
 wire [31:0] late=late_pair ? bg_result[95:64] : bg_result[63:32];
 assign idle=(state==IDLE) && !rst;
 // 17 matches without recruitment/training, 22 reads the frozen wave history.
 // No direct injection of a known winning cell or any object ID, no op 25.
 assign bg_start=!rst && bg_available && (state==MATCH || state==READ_WAVES);
 assign bg_op=state==MATCH ? 8'd17 : 8'd22;
 assign bg_packet=state==MATCH ? {72'b0,held_cue} : 88'b0;
 // neuron, not F01's one-dimensional environment. index=0, restore=write_w=0.
 // d1 makes a prediction; d3 cancels it without advancing age/RNG or learning.
 assign nn_start=!rst && (state==SENSE || state==CANCEL);
 assign nn_op=state==SENSE ? 8'hd1 : 8'hd3;
 assign nn_packet=state==SENSE ? {175'b0,held_demand,11'b0,fuel,presented} : 256'b0;
 always @(posedge clk) begin
  done<=0;
  if(rst)begin
   state<=IDLE;fault<=0;valid<=0;ticks<=0;observed<=0;presented<=0;
   held_cue<=0;held_demand<=0;fuel<=0;late_pair<=0;ablate<=0;
   left_score<=0;right_score<=0;motor_record<=0;no_frontier<=0;
  end else if(state!=FAILED && state!=IDLE && ticks==16'hffff)begin
   state<=FAILED;fault<=1;valid<=0;done<=1;
  end else begin
   if(state!=IDLE && state!=FAILED)ticks<=ticks+1'b1;
   case(state)
    IDLE:if(request)begin
     valid<=0;ticks<=0;held_cue<=cue;held_demand<=demand;fuel<=reserve;
     late_pair<=second_pair;ablate<=mask_late;
     observed<=0;presented<=0;left_score<=0;right_score<=0;motor_record<=0;
     if(cue==0 || reserve>24)begin fault<=1;state<=FAILED;done<=1;end
     else state<=MATCH;
    end
    MATCH:if(bg_available)state<=WAIT_MATCH;
    WAIT_MATCH:if(bg_done)state<=READ_WAVES;
    READ_WAVES:if(bg_available)state<=WAIT_WAVES;
    WAIT_WAVES:if(bg_done)begin
     observed<=bg_result[95:0];
     presented<={ablate ? 32'd0 : late,early};
     // Both normal and masked arms still issue the same sense/cancel pair.
     // A zero or missing frontier cannot count as an inferred answer.
     no_frontier<=(bg_result[31:0]==0 || early==0 || late==0);
     state<=SENSE;
    end
    SENSE:state<=WAIT_SENSE;
    WAIT_SENSE:if(nn_done)begin
     if(nn_result[47:40]!=8'h53)begin state<=FAILED;fault<=1;done<=1;end
     else begin
      left_score<=nn_left;right_score<=nn_right;motor_record<=nn_result[4:0];state<=CANCEL;
     end
    end
    CANCEL:state<=WAIT_CANCEL;
    WAIT_CANCEL:if(nn_done)begin
     done<=1;
     if(nn_result!=48'h5300000000d3)begin state<=FAILED;fault<=1;end
     else begin state<=IDLE;valid<=!no_frontier;end
    end
    FAILED:begin fault<=1;valid<=0;end
    default:begin state<=FAILED;fault<=1;done<=1;valid<=0;end
   endcase
  end
 end
endmodule
`default_nettype wire
