`timescale 1ns/1ps
`default_nettype none
// CX3 page adapter for offline implementation. One agent. No actuator pins.
// Page start commands: C0 reset, C1 local stimulus, C2 delayed result, C3 status.
// The first result word acknowledges the transaction. The rest are read-only.
module learn(input wire clk,rst,start,input wire [7:0] flags,input wire [255:0] world,
 input wire [31:0] randoms,input wire flicker,input wire [6:0] index,
 output reg done,output reg [47:0] result);
 localparam IDLE=0,RESET=1,BOOT=2,REQ=3,FB=4,WAIT_CORE=5,REPLY=6,READBACK=7;
 reg [2:0] state;
 reg committed;
 reg [7:0] code;
 reg [15:0] seed;
 // C0 only: 0 means reproduce original 1555. No RNG writes between decisions.
 wire ready,fb_ready,finished,fault,sealed,action_valid,action,resting,exploring,missing,weight_write;
 wire [95:0] ta,tb;
 wire signed [31:0] pa,pb;
 wire [15:0] rng;
 wire request=state==REQ;
 wire feedback=state==FB;
 wire read_request=start && state==IDLE && index>=16 && index<=101 && ready && !fault;
 wire read_ack;wire [47:0] readout;
 route_c_loop #(.SEED(16'h1555)) agent(
   .clk(clk),.rst(rst || state==RESET),.req(request),.op(world[1:0]),.cue(world[17:2]),
   .goal(world[18]),.reserve(world[23:19]),.mask_late(world[24]),.fb_valid(feedback),
   .successor(world[15:0]),.outcome(world[16]),.ready(ready),.fb_ready(fb_ready),
   .done(finished),.fault(fault),.sealed(sealed),.action_valid(action_valid),.action(action),
   .resting(resting),.exploring(exploring),.missing(missing),.weight_write(weight_write),
   .trace_a(ta),.trace_b(tb),.pred_a(pa),.pred_b(pb),.rng_view(rng),
   .init_seed(seed),.audit_read(read_request),.audit_index(index-7'd11),.audit_ack(read_ack),.audit_data(readout));
 // Nonzero neuron read indexes 5..90 only, never writes. Pending feedback
 // excludes weight reads. Word fields outside a valid response are not evidence.
 always @(posedge clk)begin
  done<=0;
  if(rst)begin state<=IDLE;result<=0;committed<=0;code<=0;seed<=0;end
  else begin
   if(action_valid)committed<=1;
   case(state)
    IDLE:if(start)begin
     if(index==0)begin
      result<=48'hbad0bad0bad0;code<=flags;committed<=0;
      if(flags==8'hc0 && world[255:16]==0 && !fb_ready)begin seed<=world[15:0];state<=RESET;end
      else if(flags==8'hc1 && ready && (!sealed || world[1:0]==3) && world[255:25]==0)state<=REQ;
      else if(flags==8'hc2 && fb_ready && world[255:17]==0)state<=FB;
      else if(flags==8'hc3 && world==0)state<=REPLY;
      else done<=1;
     end else if(read_request)state<=READBACK;
     else begin
      done<=1;
      case(index)
       1:result<={16'h0001,16'd0,rng};
       2:result<={16'd0,pa};3:result<={16'd0,pb};
       4:result<=ta[47:0];5:result<=ta[95:48];
       6:result<=tb[47:0];7:result<=tb[95:48];
       default:result<=0;
      endcase
     end
    end
    RESET:state<=BOOT;
    BOOT:if(ready||fault)state<=REPLY;
    REQ,FB:state<=WAIT_CORE;
    WAIT_CORE:if(fault||finished||fb_ready)state<=REPLY;
    REPLY:begin
     result<={16'h5243,code,14'd0,weight_write,missing,exploring,resting,action,committed,sealed,fault,fb_ready,ready};
     done<=1;state<=IDLE;
    end
    READBACK:if(read_ack)begin result<=readout;done<=1;state<=IDLE;end
    default:begin state<=IDLE;done<=1;result<=48'hbad0bad0bad0;end
   endcase
  end
 end
endmodule
`default_nettype wire
