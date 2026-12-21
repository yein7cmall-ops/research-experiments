`timescale 1ns/1ps
`default_nettype none
// Route C | single-agent core draft, no pins, loader or host-selected actions.
// Commands: 0 observe an independent edge; 1 explore a fork and learn its
// observed successor; 2 calibrate the readout on an already learned direct
// edge; 3 held-out two-branch choice. First test seals training until reset.
// req is a one-clock pulse while ready. Feedback is a separate one-clock
// transfer accepted only *after* fb_ready, never bundled with a command.
module route_c_loop #(
 parameter [15:0] SEED=16'h1234,
 parameter [31:0] MAX_TICKS=32'd50000000
)(
 input wire clk, rst, req,
 input wire [1:0] op,
 input wire [15:0] cue,
 input wire goal,
 input wire [4:0] reserve,
 input wire mask_late,
 input wire fb_valid,
 input wire [15:0] successor,
 input wire outcome,
 output wire ready, fb_ready,
 output reg done, fault, sealed, action_valid, action, resting, exploring, missing, weight_write,
 output reg [95:0] trace_a, trace_b,
 output reg signed [31:0] pred_a, pred_b,
 output wire [15:0] rng_view, input wire [15:0] init_seed, input wire audit_read, input wire [6:0] audit_index, output wire audit_ack, output wire [47:0] audit_data
);
 localparam [1:0] OBS=0, EXPLORE=1, DIRECT=2, TEST=3;
 localparam [4:0] BOOT=0, BOOT_ACK=1, INACTIVE=2, ACCEPT=3,
    EDGE_A=4, ACK_A=5, EDGE_B=6, ACK_B=7, ISSUE=8, COLLECT=9,
    SENSE=10, SENSE_ACK=11, RETURN_FB=12, FB_ACK=13, DECIDE=14,
    FINISH=15, BAD=16;
 reg [4:0] state;
 reg [31:0] ticks;
 reg [1:0] kind;
 reg [15:0] origin, dest, locked_phase;
 reg [4:0] fuel;
 reg need_bit, ablate, branch, actual;
 // Fixed, invertible within each action. No transition/answer in either mask.
 function automatic [15:0] motor_cue(input [15:0] x, input m);
   motor_cue=x^(m?16'haaaa:16'h5555);
 endfunction
 wire [15:0] src_pattern=(kind==EXPLORE)?motor_cue(origin,action):origin;
 wire [15:0] query_pattern=(kind==TEST)?motor_cue(origin,branch):origin;
 wire bg_start,bg_done,bg_available,nn_start,nn_done;
 wire [7:0] bg_op,nn_op;
 wire [87:0] bg_packet;
 wire [255:0] nn_packet;
 wire [127:0] bg_result;
 wire [47:0] nn_result;
 wire [31:0] p0,p1;
 wire [15:0] phase,unused_edge;
 wire bridge_idle,bridge_done,bridge_fault,bridge_valid;
 wire [95:0] waves;
 wire [63:0] presented;
 wire signed [31:0] left_score,right_score;
 wire [4:0] preview;
 assign rng_view=phase;
 assign ready=!rst && state==INACTIVE && bridge_idle && bg_available;
 assign fb_ready=!rst && state==ACCEPT;
 route_c_bridge bridge(
   .clk(clk),.rst(rst),.request(state==ISSUE),.cue(query_pattern),
   .demand(need_bit),.reserve(fuel),.second_pair(kind==TEST),.mask_late(ablate),
   .idle(bridge_idle),.done(bridge_done),.fault(bridge_fault),.valid(bridge_valid),
   .bg_start(bg_start),.bg_op(bg_op),.bg_packet(bg_packet),.bg_available(bg_available),
   .bg_done(bg_done),.bg_result(bg_result),.nn_start(nn_start),.nn_op(nn_op),
   .nn_packet(nn_packet),.nn_done(nn_done),.nn_result(nn_result),.nn_left(p0),.nn_right(p1),
   .observed(waves),.presented(presented),.left_score(left_score),.right_score(right_score),
   .motor_record(preview));
 // Original growth core, not the old UART top. No object ID or response label.
 // growth.v FINAL: bit 0 = novel (normal on first contact), bit 3 = overflow,
 // bits 63:32 = entire initial wave. Do not mistake recruitment for failure.
 wire recruitment_failed=bg_result[3] || (bg_result[63:32]==32'b0);
 wire train_edge=(state==EDGE_A || state==EDGE_B) && bg_available && !sealed;
 wire [87:0] edge_data={39'd0,(state==EDGE_A),32'd0,(state==EDGE_A?src_pattern:dest)};
 growth bg(.clk(clk),.rst(rst),.start(bg_start||train_edge),.op(bg_start?bg_op:8'd16),
   .packet(bg_start?bg_packet:edge_data),.done(bg_done),.result(bg_result),.available(bg_available));
 // One copy of the original F01 neuron. The old 1-D world is not instantiated.
 // During exploration, D2 freezes weights while advancing the motor's RNG.
 // Only DIRECT can pair an actual, post-action observation with a weight update.
 wire [63:0] direct_input=(kind==DIRECT)?presented:{4{origin}};
 wire [255:0] sense_data={175'd0,need_bit,11'd0,fuel,direct_input};
 wire [255:0] fb_data=resting?256'd0:{254'd0,(kind==EXPLORE),actual};
 wire [255:0] local_data=(state==BOOT)?{240'd0,(init_seed==0 ? SEED : init_seed)}:(state==SENSE)?sense_data:fb_data;
 wire [7:0] local_op=(state==BOOT)?8'hd0:(state==SENSE)?8'hd1:resting?8'hd8:8'hd2;
 wire local_fire=state==BOOT || (!sealed && (state==SENSE || state==RETURN_FB));
 wire reading=audit_read && ready && !req && !fb_valid && audit_index>=5 && audit_index<=90;
 assign audit_ack=nn_done;
 assign audit_data=nn_result;
 neuron nn(.clk(clk),.rst(rst),.start(nn_start||local_fire||reading),.flags(nn_start?nn_op:local_op),
   .world(nn_start?nn_packet:local_data),.index(reading ? audit_index : 7'd0),.write_w(1'b0),.restore(1'b0),
   .wa(8'd0),.wd(16'd0),.seed_in(SEED),.phase(phase),.watch_w(unused_edge),
   .left_s(p0),.right_s(p1),.done(nn_done),.result(nn_result));
 // Two different predicted trajectories have to compete. Keep the F01 current
 // scaling, latency function, rest and exploration rules. Its original single-
 // observation comparison is still used during direct training, not here.
 function automatic [5:0] drive(input signed [31:0] q,input d);
   reg signed [32:0] value;
   reg signed [32:0] units;
   begin
    value={q[31],q};if(!d)value=-value;
    if(value<0)units=-(((-value)+33'sd8191)>>>13);
    else units=(value+33'sd8191)>>>13;
    if(units>18)drive=6'd38;
    else if(units< -16)drive=6'd4;
    else drive=6'd20+units[5:0];
   end
 endfunction
 wire [7:0] l0,l1,lr;
 hh_latency lane_a(.drive(drive(pred_a,need_bit)),.latency(l0));
 hh_latency lane_b(.drive(drive(pred_b,need_bit)),.latency(l1));
 hh_latency lane_rest(.drive(6'd36-{1'b0,fuel}),.latency(lr));
 wire explore=(locked_phase[9:7]==0);
 wire pause_now=(fuel<4)||(explore?(&locked_phase[5:4]):(lr<l0 && lr<l1));
 wire choice=(explore || l0==l1)?locked_phase[6]:(l1<l0);
 // No synthesis-time shortcut if a wave is absent. Invalid pairs are logged
 // as misses, not converted to a default action or deleted from the test set.
 always @(posedge clk)begin
  done<=0;action_valid<=0;
  if(rst)begin
   state<=BOOT;fault<=0;sealed<=0;ticks<=0;kind<=0;origin<=0;dest<=0;locked_phase<=0;
   need_bit<=0;ablate<=0;branch<=0;actual<=0;fuel<=0;
   action<=0;resting<=0;exploring<=0;missing<=0;weight_write<=0;
   pred_a<=0;pred_b<=0;trace_a<=0;trace_b<=0;
  end else if(state==BAD)begin fault<=1;end
  else if(bridge_fault || (fb_valid&&!fb_ready) || (req&&!ready) ||
          (state!=INACTIVE && ticks>=MAX_TICKS))begin
   fault<=1;done<=1;state<=BAD;
  end else begin
   ticks<=(state==INACTIVE)?0:ticks+1'b1;
   case(state)
    BOOT:state<=BOOT_ACK;
    BOOT_ACK:if(nn_done)begin
     if(nn_result==48'h5300000000d0)state<=INACTIVE;else state<=BAD;
    end
    INACTIVE:if(req)begin
     origin<=cue;dest<=0;actual<=0;need_bit<=goal;fuel<=reserve;ablate<=mask_late;
     kind<=op;locked_phase<=phase;branch<=0;
     action<=0;resting<=0;exploring<=0;missing<=0;weight_write<=0;
     trace_a<=0;trace_b<=0;pred_a<=0;pred_b<=0;
     if(cue==0 || reserve>24 || (sealed && op!=TEST) || (op!=TEST && mask_late) ||
        ((op==EXPLORE || op==TEST) && (cue==16'h5555 || cue==16'haaaa)))state<=BAD;
     else case(op)
      OBS:state<=ACCEPT;
      EXPLORE:state<=SENSE;
      DIRECT:state<=ISSUE;
      TEST:begin sealed<=1;state<=ISSUE;end
     endcase
    end
    ACCEPT:if(fb_valid)begin
     if(kind!=DIRECT && successor==0)state<=BAD;
     else if(kind==OBS)begin dest<=successor;state<=EDGE_A;end
     else begin
      actual<=outcome;
      if(kind==EXPLORE)dest<=successor;
      state<=RETURN_FB;
     end
    end
    EDGE_A:if(train_edge)state<=ACK_A;
    ACK_A:if(bg_done)begin
     if(recruitment_failed)state<=BAD;
     else state<=EDGE_B;
    end
    EDGE_B:if(train_edge)state<=ACK_B;
    ACK_B:if(bg_done)begin
     if(recruitment_failed)state<=BAD;
     else state<=FINISH;
    end
    ISSUE:state<=COLLECT;
    COLLECT:if(bridge_done)begin
     if(phase!=locked_phase)state<=BAD;
     else begin
      if(!bridge_valid)missing<=1;
      if(!branch)begin trace_a<=waves;pred_a<=left_score;end
      else begin trace_b<=waves;pred_b<=right_score;end
      if(kind==DIRECT)begin
       pred_b<=right_score;
       if(bridge_valid)state<=SENSE;else state<=FINISH;
      end else if(!branch)begin branch<=1;state<=ISSUE;end
      else state<=DECIDE;
     end
    end
    SENSE:state<=SENSE_ACK;
    SENSE_ACK:if(nn_done)begin
     if(nn_result[47:40]!=8'h53 || (kind==DIRECT &&
        (p0!=pred_a || p1!=pred_b || nn_result[4:0]!=preview)))state<=BAD;
     else begin
      action<=nn_result[0];resting<=nn_result[4];exploring<=nn_result[3];
      if(nn_result[4])state<=RETURN_FB;
      else begin action_valid<=1;state<=ACCEPT;end
     end
    end
    RETURN_FB:state<=FB_ACK;
    FB_ACK:if(nn_done)begin
     if(nn_result[47:40]!=8'h53 || (resting && nn_result[7:0]!=8'hd8) ||
       (!resting && (nn_result[1:0]!={actual,action} || (kind==EXPLORE && !nn_result[2]))))state<=BAD;
     else begin
      weight_write<=!resting && !nn_result[2];
      if(kind==EXPLORE && !resting)state<=EDGE_A;else state<=FINISH;
     end
    end
    DECIDE:begin
     exploring<=explore;resting<=pause_now;action<=choice;
     action_valid<=!missing && !pause_now;state<=FINISH;
    end
    FINISH:begin done<=1;state<=INACTIVE;end
    default:state<=BAD;
   endcase
  end
 end
endmodule
`default_nettype wire
