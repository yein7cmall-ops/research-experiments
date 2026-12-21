`timescale 1ns/1ps
`default_nettype none
// One rule learner. Arguments: actor, relation, object, class, context, condition,
// valid period, report index, independent episode, source, degree (1..3). Zero = unknown.
// Read/query and load are separate. No EEPROM interface. A completed query does not modify evidence.
module relation(input wire clk,rst,start,input wire [7:0] cmd,input wire [87:0] packet,
 output reg done,output reg [127:0] result);
 reg [87:0] bank[0:31];reg [5:0] count,idx;
 reg [87:0] q;reg [3:0] term;reg [2:0] state;
 wire [87:0] r=bank[idx[4:0]];
 wire scope_ok=(r[15:0]==q[15:0])&&(r[55:48]==q[55:48])&&(r[63:56]<=q[63:56])&&(r[79:72]==1);
 wire [3:0] match,unknown;
 genvar k;
 generate for(k=0;k<4;k=k+1)begin: attr
  assign unknown[k]=(r[16+k*8+:8]==0)||(q[16+k*8+:8]==0);
  assign match[k]=r[16+k*8+:8]==q[16+k*8+:8];
 end endgenerate
 wire definite=((term&match)==term)&&((unknown&term)==0);
 wire possible=((term&(match|unknown))==term);
 wire [2:0] level=(r[87:80]==1)?3'b001:(r[87:80]==2)?3'b010:3'b100;
 reg [2:0] seen,opposite,potential;
 reg [31:0] support,contrast;
 reg [7:0] origin,obj0;
 reg diverse,other_object;
 reg [5:0] hits;
 reg [2:0] candidates;reg [15:0] survived;
 reg [31:0] posmask,negmask;
 reg [7:0] best_time;reg [3:0] best_term;
 reg [2:0] exact;reg [31:0] directmask;
 wire unique_level=seen==1||seen==2||seen==4;
 wire [5:0] drive=hits>15 ? 6'd23 : 6'd8+hits;
 wire [7:0] fired;
 hh_latency neuron(.drive(drive),.latency(fired));
 // Min 2 observations, different episodes AND objects; required counterexample outside term.
 // A possible opposing observation vetoes transfer, including one with missing fields.
 wire pass=unique_level && diverse && other_object && fired<=41 && |(opposite&~seen) && !(|(potential&~seen));
 wire [31:0] bitid=32'b1<<idx[4:0];
 localparam IDLE=0,INIT=1,SCAN=2,EVAL=3,FINISH=4;
 wire [2:0] choice=(|exact)?exact:candidates;
 wire ambiguous=(choice!=0&&choice!=1&&choice!=2&&choice!=4);
 wire [7:0] code=ambiguous?8'd3:exact!=0?8'd1:candidates!=0?8'd2:8'd0;
 always @(posedge clk)begin
  done<=0;
  if(rst)begin count<=0;state<=IDLE;done<=0;result<=0;end
  else case(state)
   IDLE:if(start)begin
    result<=0;done<=1;
    case(cmd)
     0:result<={packet,34'b0,count};
     1:count<=0;
     2:if(count<32&&packet[7:0]!=0&&packet[15:8]!=0&&packet[23:16]!=0&&packet[55:48]!=0&&packet[63:56]!=0&&packet[71:64]!=0&&packet[79:72]==1&&packet[87:80]>0&&packet[87:80]<=3)begin
      bank[count[4:0]]<=packet;count<=count+1'b1;result<={packet,34'b0,count+1'b1};end
      else result<=128'hff;
     3:if(packet[7:0]!=0&&packet[15:8]!=0&&packet[55:48]!=0&&packet[87:64]==0)begin
       q<=packet;term<=1;state<=INIT;done<=0;candidates<=0;survived<=0;posmask<=0;negmask<=0;best_time<=241;best_term<=0;exact<=0;directmask<=0;
      end else result<=128'hff;
     default:result<=128'hff;
    endcase
   end
   INIT:begin idx<=0;hits<=0;origin<=0;obj0<=0;diverse<=0;other_object<=0;seen<=0;opposite<=0;potential<=0;support<=0;contrast<=0;state<=SCAN;end
   SCAN:if(idx==count)state<=EVAL;else begin
    idx<=idx+1'b1;
    if(scope_ok)begin
     if(term==1&&(&match)&&unknown==0)begin exact<=exact|level;directmask<=directmask|bitid;end
     if(definite)begin
      support<=support|bitid;seen<=seen|level;hits<=hits+1'b1;
      if(hits==0)begin origin<=r[71:64];obj0<=r[23:16];end
      else begin if(origin!=r[71:64])diverse<=1;if(obj0!=r[23:16])other_object<=1;end
     end else if(possible)potential<=potential|level;
     else begin opposite<=opposite|level;contrast<=contrast|bitid;end
    end
   end
   EVAL:begin
    if(pass)begin
     survived[term]<=1;candidates<=candidates|seen;
     if(fired<best_time)begin best_time<=fired;best_term<=term;posmask<=support;negmask<=contrast;end
    end
    if(term==15)state<=FINISH;else begin term<=term+1'b1;state<=INIT;end
   end
   FINISH:begin
    result<={10'b0,count,(|exact)?32'd0:negmask,(|exact)?directmask:posmask,survived,best_time,4'b0,best_term,5'b0,choice,code};
    state<=IDLE;done<=1;
   end
   default:state<=IDLE;
  endcase
 end
endmodule
`default_nettype wire
